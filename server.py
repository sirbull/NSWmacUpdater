#!/usr/bin/env python3
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid
import webbrowser
import zipfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

APP_VERSION = "2.0.0"
HOST = "127.0.0.1"
PORT = 8765
APP_DIR = Path(__file__).resolve().parent
WEB_DIR = APP_DIR / "web"
UPLOAD_DIR = Path(tempfile.gettempdir()) / "switch-sd-updater-uploads"
BACKUP_ROOT = Path.home() / "Documents" / "Switch SD Updater Backups"
LOG_ROOT = Path.home() / "Library" / "Logs"
APP_LOG = LOG_ROOT / "SwitchSDUpdaterWeb.log"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
LOG_ROOT.mkdir(parents=True, exist_ok=True)

jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()
install_lock = threading.Lock()

def app_log(message: str):
    line = f"{dt.datetime.now().isoformat(timespec='seconds')} {message}\n"
    with APP_LOG.open("a", encoding="utf-8") as f:
        f.write(line)

def json_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")

def safe_repo(value: str) -> str:
    value = value.strip()
    value = re.sub(r"^https?://github\.com/", "", value, flags=re.I)
    value = re.sub(r"^github\.com/", "", value, flags=re.I)
    value = value.removesuffix(".git").strip("/")
    parts = value.split("/")
    if len(parts) < 2:
        raise ValueError("Ugyldig GitHub-repository.")
    owner, repo = parts[0], parts[1]
    if not re.fullmatch(r"[A-Za-z0-9._-]+", owner) or not re.fullmatch(r"[A-Za-z0-9._-]+", repo):
        raise ValueError("Ugyldig GitHub-repository.")
    return f"{owner}/{repo}"

def github_releases(repo_input: str):
    repo = safe_repo(repo_input)
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/releases?per_page=30",
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Switch-SD-Updater/{APP_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    if not isinstance(data, list):
        raise RuntimeError(data.get("message", "Uventet svar fra GitHub"))
    result = []
    for rel in data:
        assets = []
        for a in rel.get("assets", []):
            assets.append({
                "name": a.get("name", ""),
                "url": a.get("browser_download_url", ""),
                "size": a.get("size", 0),
            })
        result.append({
            "tag": rel.get("tag_name", ""),
            "name": rel.get("name") or rel.get("tag_name", ""),
            "date": (rel.get("published_at") or "")[:10],
            "prerelease": bool(rel.get("prerelease")),
            "assets": assets,
        })
    return {"repo": repo, "releases": result}

def list_volumes():
    volumes = []
    volumes_dir = Path("/Volumes")
    if not volumes_dir.exists():
        return volumes
    for p in sorted(volumes_dir.iterdir(), key=lambda x: x.name.lower()):
        try:
            if not p.is_dir():
                continue
            # Exact mounted volume root only.
            resolved = p.resolve()
            # We still return symlinked /Volumes entries, but validate later.
            writable = os.access(p, os.W_OK)
            statv = os.statvfs(p)
            free = statv.f_bavail * statv.f_frsize
            total = statv.f_blocks * statv.f_frsize
            volumes.append({
                "name": p.name,
                "path": str(p),
                "writable": writable,
                "free": free,
                "total": total,
                "has_atmosphere": (p / "atmosphere").is_dir(),
                "has_bootloader": (p / "bootloader").is_dir(),
                "has_nintendo": (p / "Nintendo").exists(),
                "has_payload_bin": (p / "payload.bin").is_file(),
                "has_fusee_root": (p / "fusee.bin").is_file(),
                "has_fusee_hekate": (p / "bootloader" / "payloads" / "fusee.bin").is_file(),
            })
        except Exception:
            continue
    return volumes

def validate_sd_root(raw: str) -> Path:
    p = Path(raw)
    if p.parent != Path("/Volumes"):
        raise ValueError("Velg roten av et montert volum under /Volumes.")
    if not p.exists() or not p.is_dir():
        raise ValueError("Det valgte volumet finnes ikke.")
    test = p / f".switch_sd_updater_write_test_{os.getpid()}"
    try:
        with test.open("wb") as f:
            f.write(b"ok")
    except Exception as e:
        raise ValueError(f"Volumet er ikke skrivbart: {e}")
    finally:
        try:
            test.unlink(missing_ok=True)
            (p / f"._{test.name}").unlink(missing_ok=True)
        except Exception:
            pass
    return p

def safe_zip_members(zf: zipfile.ZipFile):
    members = []
    for info in zf.infolist():
        name = info.filename.replace("\\", "/")
        pure = PurePosixPath(name)
        if pure.is_absolute() or ".." in pure.parts:
            raise ValueError(f"Utrygg filsti i ZIP: {name}")
        unix_mode = (info.external_attr >> 16) & 0o170000
        if unix_mode == stat.S_IFLNK:
            raise ValueError(f"ZIP inneholder symbolsk lenke: {name}")
        members.append(info)
    return members

def new_job(label: str):
    jid = uuid.uuid4().hex
    with jobs_lock:
        jobs[jid] = {
            "id": jid,
            "label": label,
            "state": "queued",
            "percent": 0,
            "logs": [],
            "created": time.time(),
            "backup": "",
            "error": "",
        }
    return jid

def update_job(jid: str, *, log=None, percent=None, state=None, backup=None, error=None):
    with jobs_lock:
        j = jobs[jid]
        if log is not None:
            stamp = dt.datetime.now().strftime("%H:%M:%S")
            j["logs"].append(f"[{stamp}] {log}")
            if len(j["logs"]) > 1200:
                j["logs"] = j["logs"][-1200:]
            app_log(f"JOB {jid[:8]} {log}")
        if percent is not None:
            j["percent"] = max(0, min(100, int(percent)))
        if state is not None:
            j["state"] = state
        if backup is not None:
            j["backup"] = backup
        if error is not None:
            j["error"] = error

def download_to(url: str, dest: Path, jid: str, label: str):
    update_job(jid, log=f"Laster ned {label} …")
    req = urllib.request.Request(url, headers={"User-Agent": f"Switch-SD-Updater/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=45) as r, dest.open("wb") as out:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1024 * 256)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if total:
                # Reserve 0-18% for downloads.
                update_job(jid, percent=min(18, int(done / total * 18)))
    update_job(jid, log=f"Nedlasting ferdig: {label} ({dest.stat().st_size/1024/1024:.1f} MB)")

def maybe_unwrap_stage(stage: Path, jid: str):
    entries = list(stage.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        only = entries[0]
        markers = [(only / x).exists() for x in ("atmosphere", "bootloader", "switch")]
        if any(markers):
            update_job(jid, log=f"ZIP har yttermappe '{only.name}'. Bruker innholdet som SD-rot.")
            tmp = stage.parent / (stage.name + "_unwrapped")
            tmp.mkdir()
            for child in only.iterdir():
                shutil.move(str(child), str(tmp / child.name))
            shutil.rmtree(stage)
            tmp.rename(stage)

def extract_zip(zip_path: Path, stage: Path, jid: str):
    update_job(jid, log=f"Kontrollerer ZIP: {zip_path.name}", percent=20)
    with zipfile.ZipFile(zip_path) as zf:
        members = safe_zip_members(zf)
        files = [m for m in members if not m.is_dir()]
        total = max(1, len(files))
        stage.mkdir(parents=True, exist_ok=True)
        done = 0
        for info in members:
            name = info.filename.replace("\\", "/")
            pure = PurePosixPath(name)
            if any(part in ("", ".") for part in pure.parts):
                pass
            # Drop macOS noise already present in package.
            if pure.name == ".DS_Store" or pure.name.startswith("._"):
                continue
            target = stage.joinpath(*pure.parts)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 256)
            done += 1
            if done == 1 or done % 20 == 0 or done == total:
                update_job(jid, log=f"Pakker ut: {name}", percent=20 + int(done / total * 20))
    maybe_unwrap_stage(stage, jid)
    update_job(jid, log="ZIP er pakket ut og validert.", percent=40)

def collect_stage_files(stage: Path):
    return [p for p in stage.rglob("*") if p.is_file()]

def backup_and_copy(stage: Path, sd: Path, backup: Path, jid: str, label: str):
    files = collect_stage_files(stage)
    if not files:
        raise ValueError("Pakken inneholder ingen filer.")
    update_job(jid, log=f"{label}: {len(files)} filer skal behandles.")
    backup.mkdir(parents=True, exist_ok=True)
    total = len(files)

    for i, src in enumerate(files, start=1):
        rel = src.relative_to(stage)
        dst = sd / rel
        bak = backup / rel

        if dst.exists() and dst.is_file():
            bak.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dst, bak)

        dst.parent.mkdir(parents=True, exist_ok=True)
        # copyfile deliberately does not copy xattrs/resource forks.
        shutil.copyfile(src, dst)

        if i == 1 or i % 15 == 0 or i == total:
            update_job(
                jid,
                log=f"Kopierer {label}: {rel.as_posix()}",
                percent=42 + int(i / total * 45),
            )

    # Remove AppleDouble/Finder metadata only below top-level directories touched by this package.
    touched_top = {p.relative_to(stage).parts[0] for p in files if p.relative_to(stage).parts}
    cleaned = 0
    for top in touched_top:
        target = sd / top
        if target.is_dir():
            for noise in target.rglob("*"):
                if noise.is_file() and (noise.name == ".DS_Store" or noise.name.startswith("._")):
                    try:
                        noise.unlink()
                        cleaned += 1
                    except Exception:
                        pass
        elif target.is_file():
            ad = target.parent / ("._" + target.name)
            if ad.exists():
                try:
                    ad.unlink()
                    cleaned += 1
                except Exception:
                    pass
    update_job(jid, log=f"{label}: kopiering ferdig. Fjernet {cleaned} macOS-metadatafiler.", percent=88)

def find_hekate_payload(stage: Path):
    candidates = sorted(stage.glob("hekate_ctcaer_*.bin"))
    return candidates[0] if candidates else None

def backup_single(src: Path, backup: Path, sd: Path):
    if src.exists() and src.is_file():
        rel = src.relative_to(sd)
        out = backup / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, out)

def install_extra_file(src: Path, dst: Path, backup: Path, sd: Path, jid: str, desc: str):
    if dst.exists():
        backup_single(dst, backup, sd)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    ad = dst.parent / ("._" + dst.name)
    ad.unlink(missing_ok=True)
    update_job(jid, log=desc)

def run_install(jid: str, spec: dict):
    if not install_lock.acquire(blocking=False):
        update_job(jid, state="error", error="En annen installasjon kjører allerede.", log="Avbrutt: en annen installasjon kjører.")
        return
    work = Path(tempfile.mkdtemp(prefix="switch-sd-updater-job-"))
    try:
        update_job(jid, state="running", log="Starter installasjon.", percent=1)
        sd = validate_sd_root(spec["sd_root"])
        update_job(jid, log=f"SD-kort: {sd}")

        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        session_backup = BACKUP_ROOT / stamp
        session_backup.mkdir(parents=True, exist_ok=True)
        update_job(jid, backup=str(session_backup), log=f"Backup: {session_backup}")

        packages = spec.get("packages", [])
        if not packages:
            raise ValueError("Ingen pakker er valgt.")

        for package_index, pkg in enumerate(packages, start=1):
            kind = pkg.get("kind", "package")
            label = pkg.get("label") or kind
            update_job(jid, log=f"=== {label} ===")

            zip_path = work / f"{package_index}_{re.sub(r'[^A-Za-z0-9._-]+', '_', label)}.zip"
            if pkg.get("upload_id"):
                uploaded = UPLOAD_DIR / pkg["upload_id"]
                if not uploaded.is_file():
                    raise ValueError("Den opplastede ZIP-filen finnes ikke lenger.")
                shutil.copyfile(uploaded, zip_path)
                update_job(jid, log=f"Bruker opplastet ZIP: {pkg.get('filename', uploaded.name)}")
            else:
                url = pkg.get("zip_url", "")
                if not url.startswith("https://"):
                    raise ValueError("Ugyldig nedlastings-URL.")
                download_to(url, zip_path, jid, zip_path.name)

            stage = work / f"stage_{package_index}"
            extract_zip(zip_path, stage, jid)
            pkg_backup = session_backup / f"{package_index}_{re.sub(r'[^A-Za-z0-9._-]+', '_', label)}"
            backup_and_copy(stage, sd, pkg_backup, jid, label)

            if kind == "atmosphere":
                fusee_target = pkg.get("fusee_target", "none")
                fusee_url = pkg.get("fusee_url", "")
                if fusee_target != "none" and fusee_url:
                    fusee_tmp = work / f"fusee_{package_index}.bin"
                    download_to(fusee_url, fusee_tmp, jid, "fusee.bin")
                    if fusee_target == "hekate":
                        dst = sd / "bootloader" / "payloads" / "fusee.bin"
                    elif fusee_target == "root":
                        dst = sd / "fusee.bin"
                    else:
                        dst = None
                    if dst:
                        install_extra_file(
                            fusee_tmp, dst, pkg_backup, sd, jid,
                            f"Oppdaterte {dst.relative_to(sd).as_posix()} fra samme Atmosphère-release."
                        )

            if kind == "hekate" and pkg.get("replace_payload_bin"):
                payload = find_hekate_payload(stage)
                if payload:
                    dst = sd / "payload.bin"
                    install_extra_file(
                        payload, dst, pkg_backup, sd, jid,
                        "Erstattet payload.bin på SD-roten med valgt Hekate-payload."
                    )
                else:
                    update_job(jid, log="Fant ingen hekate_ctcaer_*.bin i Hekate-pakken; payload.bin ble ikke endret.")

        update_job(jid, log="Synkroniserer filsystemet …", percent=97)
        try:
            os.sync()
        except Exception:
            pass
        update_job(jid, log="Ferdig. Mat ut SD-kortet fra Finder før du tar det ut.", percent=100, state="done")
    except Exception as e:
        update_job(jid, state="error", error=str(e), log=f"FEIL: {e}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        install_lock.release()

class Handler(BaseHTTPRequestHandler):
    server_version = f"SwitchSDUpdater/{APP_VERSION}"

    def log_message(self, fmt, *args):
        app_log("HTTP " + (fmt % args))

    def send_json(self, obj, status=200):
        data = json_bytes(obj)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def serve_file(self, path: Path, content_type: str):
        if not path.is_file():
            self.send_error(404)
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path
        q = urllib.parse.parse_qs(u.query)

        if path == "/":
            return self.serve_file(WEB_DIR / "index.html", "text/html; charset=utf-8")
        if path == "/app.js":
            return self.serve_file(WEB_DIR / "app.js", "application/javascript; charset=utf-8")
        if path == "/style.css":
            return self.serve_file(WEB_DIR / "style.css", "text/css; charset=utf-8")
        if path == "/api/health":
            return self.send_json({"ok": True, "version": APP_VERSION})
        if path == "/api/volumes":
            return self.send_json({"volumes": list_volumes()})
        if path == "/api/releases":
            try:
                repo = q.get("repo", [""])[0]
                return self.send_json(github_releases(repo))
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)
        if path.startswith("/api/jobs/"):
            jid = path.rsplit("/", 1)[-1]
            with jobs_lock:
                job = jobs.get(jid)
                if not job:
                    return self.send_json({"error": "Jobben finnes ikke."}, 404)
                return self.send_json(job)
        self.send_error(404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path
        q = urllib.parse.parse_qs(u.query)

        if path == "/api/upload":
            try:
                name = q.get("name", ["package.zip"])[0]
                if not name.lower().endswith(".zip"):
                    raise ValueError("Bare ZIP-filer støttes.")
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0:
                    raise ValueError("Tom opplasting.")
                max_size = 1024 * 1024 * 1024  # 1 GiB
                if length > max_size:
                    raise ValueError("ZIP-filen er større enn 1 GiB.")
                upload_id = uuid.uuid4().hex + ".zip"
                dest = UPLOAD_DIR / upload_id
                remaining = length
                with dest.open("wb") as out:
                    while remaining:
                        chunk = self.rfile.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise IOError("Opplastingen ble avbrutt.")
                        out.write(chunk)
                        remaining -= len(chunk)
                # Quick structural validation.
                with zipfile.ZipFile(dest) as zf:
                    safe_zip_members(zf)
                digest = hashlib.sha256(dest.read_bytes()).hexdigest()
                return self.send_json({
                    "ok": True,
                    "upload_id": upload_id,
                    "filename": name,
                    "size": length,
                    "sha256": digest,
                })
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)

        if path == "/api/install":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                spec = json.loads(body.decode("utf-8"))
                validate_sd_root(spec.get("sd_root", ""))
                jid = new_job("Switch SD update")
                t = threading.Thread(target=run_install, args=(jid, spec), daemon=True)
                t.start()
                return self.send_json({"ok": True, "job_id": jid})
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)

        self.send_error(404)

def open_browser():
    time.sleep(0.8)
    webbrowser.open(f"http://{HOST}:{PORT}/")

def main():
    app_log(f"Starting version {APP_VERSION}")
    print("")
    print("Switch SD Updater Web")
    print("=====================")
    print(f"Åpner: http://{HOST}:{PORT}/")
    print("")
    print("Dette terminalvinduet er med vilje synlig.")
    print("La det stå åpent mens du bruker web-grensesnittet.")
    print("Trykk Ctrl+C her for å stoppe appen.")
    print("")
    print(f"Loggfil: {APP_LOG}")
    print("")
    threading.Thread(target=open_browser, daemon=True).start()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopper …")
    finally:
        httpd.server_close()

if __name__ == "__main__":
    main()
