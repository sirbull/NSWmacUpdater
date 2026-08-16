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
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import uuid
import webbrowser
import zipfile
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

APP_VERSION = "1.0.1"
HOST = "127.0.0.1"
PORT = 8765
IS_STANDALONE = bool(getattr(sys, "frozen", False))
APP_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
WEB_DIR = APP_DIR / "web"
UPLOAD_DIR = Path(tempfile.gettempdir()) / "switch-sd-updater-uploads"
APP_DATA_ROOT = Path.home() / "Library" / "Application Support" / "Switch SD Updater"
BACKUP_ROOT = APP_DATA_ROOT / "Backups"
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

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def remove_uploaded_files():
    for path in UPLOAD_DIR.iterdir():
        try:
            path.unlink()
        except OSError:
            pass

def safe_repo(value: str) -> str:
    value = value.strip()
    value = re.sub(r"^https?://github\.com/", "", value, flags=re.I)
    value = re.sub(r"^github\.com/", "", value, flags=re.I)
    value = value.removesuffix(".git").strip("/")
    parts = value.split("/")
    if len(parts) < 2:
        raise ValueError("Invalid GitHub repository.")
    owner, repo = parts[0], parts[1]
    if not re.fullmatch(r"[A-Za-z0-9._-]+", owner) or not re.fullmatch(r"[A-Za-z0-9._-]+", repo):
        raise ValueError("Invalid GitHub repository.")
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
        raise RuntimeError(data.get("message", "Unexpected response from GitHub"))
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

def approved_rcm_payload_url(value: str) -> str:
    """Allow only the official payload assets exposed by the Injector UI.

    The local server proxies these downloads because GitHub release assets do
    not reliably provide the CORS headers required by WebUSB's browser UI.
    Keeping the allow-list here avoids turning this endpoint into a general
    local network fetch proxy.
    """
    url = value.strip()
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() != "github.com":
        raise ValueError("Only official GitHub payload release assets can be downloaded.")
    path = urllib.parse.unquote(parsed.path)
    hekate = re.fullmatch(
        r"/CTCaer/hekate/releases/download/[^/]+/hekate_ctcaer_[^/]+\.bin", path, re.I
    )
    fusee = re.fullmatch(
        r"/Atmosphere-NX/Atmosphere/releases/download/[^/]+/fusee\.bin", path, re.I
    )
    if not (hekate or fusee):
        raise ValueError("That is not a supported official Hekate or fusee payload asset.")
    return url

def download_rcm_payload(url: str) -> bytes:
    approved_url = approved_rcm_payload_url(url)
    req = urllib.request.Request(
        approved_url,
        headers={"User-Agent": f"Switch-SD-Updater/{APP_VERSION}"},
    )
    max_size = 16 * 1024 * 1024
    with urllib.request.urlopen(req, timeout=45) as response:
        length = int(response.headers.get("Content-Length") or 0)
        if length > max_size:
            raise ValueError("The payload is unexpectedly large.")
        payload = response.read(max_size + 1)
    if not payload or len(payload) > max_size:
        raise ValueError("The payload download is invalid or unexpectedly large.")
    return payload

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
        raise ValueError("Select the root of a mounted volume under /Volumes.")
    if not p.exists() or not p.is_dir():
        raise ValueError("The selected volume does not exist.")
    test = p / f".switch_sd_updater_write_test_{os.getpid()}"
    try:
        with test.open("wb") as f:
            f.write(b"ok")
    except Exception as e:
        raise ValueError(f"The volume is not writable: {e}")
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
            raise ValueError(f"Unsafe path in ZIP archive: {name}")
        unix_mode = (info.external_attr >> 16) & 0o170000
        if unix_mode == stat.S_IFLNK:
            raise ValueError(f"ZIP archive contains a symbolic link: {name}")
        members.append(info)
    return members

def safe_relative_path(value: str) -> Path:
    pure = PurePosixPath(value)
    if pure.is_absolute() or not pure.parts or ".." in pure.parts:
        raise ValueError("Backup contains an unsafe file path.")
    return Path(*pure.parts)

def backup_path(backup_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9._-]+", backup_id):
        raise ValueError("Invalid backup ID.")
    path = BACKUP_ROOT / backup_id
    if path.parent != BACKUP_ROOT or not path.is_dir():
        raise ValueError("Backup not found.")
    return path

def write_backup_metadata(context: dict):
    metadata_path = context["path"] / "metadata.json"
    temporary = context["path"] / "metadata.json.tmp"
    temporary.write_text(json.dumps(context["metadata"], ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(metadata_path)

def unique_backup_folder(now: dt.datetime) -> Path:
    base = now.strftime("backup-%d.%m.%Y-%H.%M.%S")
    candidate = BACKUP_ROOT / base
    suffix = 2
    while candidate.exists():
        candidate = BACKUP_ROOT / f"{base}-{suffix}"
        suffix += 1
    return candidate

def create_backup_context(sd: Path, package_labels: list[str], reason="update") -> dict:
    now = dt.datetime.now()
    folder = unique_backup_folder(now)
    folder.mkdir(parents=True)
    metadata = {
        "id": folder.name,
        "name": folder.name,
        "created": now.isoformat(timespec="seconds"),
        "sd_name": sd.name,
        "packages": package_labels,
        "reason": reason,
        "status": "in_progress",
        "items": [],
    }
    context = {"path": folder, "metadata": metadata, "tracked": set()}
    write_backup_metadata(context)
    return context

def record_before_change(target: Path, sd: Path, context: dict | None):
    if context is None:
        return
    relative = target.relative_to(sd).as_posix()
    if relative in context["tracked"]:
        return
    context["tracked"].add(relative)
    item = {"path": relative, "action": "create"}
    if target.exists():
        if not target.is_file():
            raise ValueError(f"Cannot replace a folder with a file: {relative}")
        saved = context["path"] / "files" / safe_relative_path(relative)
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(target, saved)
        item["action"] = "replace"
    context["metadata"]["items"].append(item)

def finish_backup(context: dict | None, status: str):
    if context is None:
        return
    context["metadata"]["status"] = status
    context["metadata"]["item_count"] = len(context["metadata"]["items"])
    write_backup_metadata(context)

def load_backup(backup_id: str) -> tuple[Path, dict]:
    path = backup_path(backup_id)
    metadata_path = path / "metadata.json"
    if not metadata_path.is_file():
        raise ValueError("Backup metadata is missing.")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    return path, metadata

def folder_size(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            pass
    return total

def list_backups():
    backups = []
    for path in BACKUP_ROOT.iterdir():
        if not path.is_dir() or not (path / "metadata.json").is_file():
            continue
        try:
            metadata = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
            backups.append({
                "id": path.name,
                "name": metadata.get("name") or path.name,
                "created": metadata.get("created", ""),
                "sd_name": metadata.get("sd_name", ""),
                "packages": metadata.get("packages", []),
                "reason": metadata.get("reason", "update"),
                "status": metadata.get("status", "unknown"),
                "item_count": len(metadata.get("items", [])),
                "size": folder_size(path),
            })
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    backups.sort(key=lambda item: item["created"], reverse=True)
    return {"backups": backups, "folder": str(BACKUP_ROOT)}

def safe_homebrew_name(value: str, filename: str) -> str:
    candidate = value.strip() or Path(filename).stem
    candidate = re.sub(r"[^A-Za-z0-9._-]+", "-", candidate).strip(".-")
    if not candidate:
        raise ValueError("Enter a valid Homebrew app folder name.")
    return candidate[:100]

def safe_firmware_folder_name(filename: str) -> str:
    """Derive a stable, safe SD-card folder name from a firmware ZIP name."""
    candidate = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(filename).stem).strip(".-")
    if not candidate:
        raise ValueError("The firmware ZIP needs a valid filename.")
    return candidate[:100]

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
            "result": {},
        }
    return jid

def update_job(jid: str, *, log=None, percent=None, state=None, backup=None, error=None, result=None):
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
        if result is not None:
            j["result"] = result

def progress_between(start: float, end: float, fraction: float) -> int:
    return int(start + (end - start) * max(0.0, min(1.0, fraction)))

def download_to(url: str, dest: Path, jid: str, label: str, progress_start=2, progress_end=18):
    update_job(jid, log=f"Downloading {label} …")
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
                update_job(jid, percent=progress_between(progress_start, progress_end, done / total))
    update_job(jid, log=f"Download complete: {label} ({dest.stat().st_size/1024/1024:.1f} MB)")

def maybe_unwrap_stage(stage: Path, jid: str):
    entries = list(stage.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        only = entries[0]
        markers = [(only / x).exists() for x in ("atmosphere", "bootloader", "switch")]
        if any(markers):
            update_job(jid, log=f"ZIP has an outer folder named '{only.name}'. Using its contents as the SD root.")
            tmp = stage.parent / (stage.name + "_unwrapped")
            tmp.mkdir()
            for child in only.iterdir():
                shutil.move(str(child), str(tmp / child.name))
            shutil.rmtree(stage)
            tmp.rename(stage)

def extract_zip(zip_path: Path, stage: Path, jid: str, progress_start=20, progress_end=40):
    update_job(jid, log=f"Validating ZIP: {zip_path.name}", percent=progress_start)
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
                update_job(jid, log=f"Extracting: {name}", percent=progress_between(progress_start, progress_end, done / total))
    maybe_unwrap_stage(stage, jid)
    update_job(jid, log="ZIP archive extracted and validated.", percent=progress_end)

def collect_stage_files(stage: Path):
    return [p for p in stage.rglob("*") if p.is_file()]

def is_macos_metadata_file(name: str) -> bool:
    """Return whether a filename is harmless Finder metadata on an SD card.

    Keep this deliberately narrow. Files such as dot-prefixed configuration
    files can be meaningful to homebrew, while Finder's .DS_Store and
    AppleDouble (._*) sidecars contain only macOS metadata.
    """
    return name == ".DS_Store" or name.startswith("._")

def find_macos_metadata_files(sd: Path, jid: str) -> list[Path]:
    """Scan an SD card without following directory symlinks."""
    matches = []
    scanned = 0
    for directory, _, filenames in os.walk(sd, followlinks=False):
        for name in filenames:
            scanned += 1
            if is_macos_metadata_file(name):
                matches.append(Path(directory) / name)
            if scanned % 1000 == 0:
                update_job(jid, log=f"Scanning for macOS metadata: {scanned:,} files checked.")
    return matches

def run_macos_metadata_cleanup(jid: str, sd_root: str):
    if not install_lock.acquire(blocking=False):
        update_job(jid, state="error", error="Another installation or restore is already running.", log="Stopped: the SD card is busy.")
        return
    backup_context = None
    try:
        update_job(jid, state="running", log="Scanning the SD card for Finder metadata.", percent=1)
        sd = validate_sd_root(sd_root)
        matches = find_macos_metadata_files(sd, jid)
        if not matches:
            update_job(
                jid,
                log="Scan complete. Removed 0 macOS metadata files; no changes were needed.",
                percent=100,
                state="done",
                result={"removed_metadata_files": 0},
            )
            return

        backup_context = create_backup_context(sd, ["macOS metadata cleanup"], "metadata_cleanup")
        update_job(jid, backup=str(backup_context["path"]), log=f"Found {len(matches)} macOS metadata file(s). Created a restore backup.", percent=8)
        for index, target in enumerate(matches, start=1):
            # Track the original before deletion so this cleanup is reversible.
            record_before_change(target, sd, backup_context)
            target.unlink()
            if index == 1 or index % 50 == 0 or index == len(matches):
                write_backup_metadata(backup_context)
                update_job(
                    jid,
                    log=f"Removed macOS metadata: {target.relative_to(sd).as_posix()}",
                    percent=progress_between(8, 96, index / len(matches)),
                )
        finish_backup(backup_context, "complete")
        try:
            os.sync()
        except Exception:
            pass
        update_job(
            jid,
            log=f"Scan complete. Removed {len(matches)} macOS metadata file(s). Eject the SD card in Finder before removing it.",
            percent=100,
            state="done",
            result={"removed_metadata_files": len(matches)},
        )
    except Exception as error:
        finish_backup(backup_context, "incomplete")
        update_job(jid, state="error", error=str(error), log=f"ERROR: {error}")
    finally:
        install_lock.release()

def backup_and_copy(
    stage: Path,
    sd: Path,
    backup_context: dict | None,
    jid: str,
    label: str,
    progress_start=42,
    progress_end=88,
    destination_root: Path | None = None,
    clean_destination_root=False,
):
    files = collect_stage_files(stage)
    if not files:
        raise ValueError("The package contains no files.")
    update_job(jid, log=f"{label}: processing {len(files)} files.")
    total = len(files)
    destination_root = destination_root or sd

    for i, src in enumerate(files, start=1):
        rel = src.relative_to(stage)
        dst = destination_root / rel
        record_before_change(dst, sd, backup_context)
        dst.parent.mkdir(parents=True, exist_ok=True)
        # copyfile deliberately does not copy xattrs/resource forks.
        shutil.copyfile(src, dst)

        if i == 1 or i % 15 == 0 or i == total:
            if backup_context:
                write_backup_metadata(backup_context)
            update_job(
                jid,
                log=f"Copying {label}: {rel.as_posix()}",
                percent=progress_between(progress_start, progress_end, i / total),
            )

    # Remove AppleDouble/Finder metadata only below directories touched by this package.
    # Firmware archives get a dedicated destination, so clean that complete
    # destination rather than leaving old Finder sidecars inside it.
    touched_top = {p.relative_to(stage).parts[0] for p in files if p.relative_to(stage).parts}
    cleanup_roots = [destination_root] if clean_destination_root else [destination_root / top for top in touched_top]
    cleaned = 0
    for target in cleanup_roots:
        if target.is_dir():
            for noise in target.rglob("*"):
                if noise.is_file() and is_macos_metadata_file(noise.name):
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
    update_job(jid, log=f"{label}: copy complete. Removed {cleaned} macOS metadata files.", percent=progress_end)

def find_hekate_payload(stage: Path):
    candidates = sorted(stage.glob("hekate_ctcaer_*.bin"))
    return candidates[0] if candidates else None

def install_extra_file(src: Path, dst: Path, backup_context: dict | None, sd: Path, jid: str, desc: str):
    record_before_change(dst, sd, backup_context)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)
    ad = dst.parent / ("._" + dst.name)
    ad.unlink(missing_ok=True)
    update_job(jid, log=desc)
    if backup_context:
        write_backup_metadata(backup_context)

def run_install(jid: str, spec: dict):
    if not install_lock.acquire(blocking=False):
        update_job(jid, state="error", error="Another installation is already running.", log="Stopped: another installation is already running.")
        return
    work = Path(tempfile.mkdtemp(prefix="switch-sd-updater-job-"))
    backup_context = None
    try:
        update_job(jid, state="running", log="Starting installation.", percent=1)
        sd = validate_sd_root(spec["sd_root"])
        update_job(jid, log=f"SD card: {sd}")

        packages = spec.get("packages", [])
        if not packages:
            raise ValueError("No packages were selected.")
        if spec.get("create_backup", True):
            backup_context = create_backup_context(sd, [pkg.get("label", "Package") for pkg in packages])
            update_job(jid, backup=str(backup_context["path"]), log=f"Backup created: {backup_context['path'].name}")
        else:
            update_job(jid, log="The user chose to continue without a backup.")

        for package_index, pkg in enumerate(packages, start=1):
            kind = pkg.get("kind", "package")
            label = pkg.get("label") or kind
            update_job(jid, log=f"=== {label} ===")
            package_start = 2 + ((package_index - 1) / len(packages)) * 93
            package_end = 2 + (package_index / len(packages)) * 93
            package_span = package_end - package_start
            download_end = package_start + package_span * 0.18
            extract_start = package_start + package_span * 0.20
            extract_end = package_start + package_span * 0.45
            copy_start = package_start + package_span * 0.47
            copy_end = package_start + package_span * 0.90

            file_type = pkg.get("file_type", "zip").lower()
            if file_type not in ("zip", "nro"):
                raise ValueError(f"Unsupported package type: {file_type}")
            original_name = Path(pkg.get("filename") or f"{label}.{file_type}").name
            package_path = work / f"{package_index}_{re.sub(r'[^A-Za-z0-9._-]+', '_', original_name)}"
            if pkg.get("upload_id"):
                uploaded = UPLOAD_DIR / pkg["upload_id"]
                if not uploaded.is_file():
                    raise ValueError("The uploaded package is no longer available.")
                shutil.copyfile(uploaded, package_path)
                update_job(jid, log=f"Using uploaded file: {original_name}")
                update_job(jid, percent=download_end)
            else:
                url = pkg.get("download_url") or pkg.get("zip_url", "")
                if not url.startswith("https://"):
                    raise ValueError("Invalid download URL.")
                download_to(url, package_path, jid, original_name, package_start, download_end)

            if file_type == "nro":
                if not original_name.lower().endswith(".nro"):
                    raise ValueError("A Homebrew NRO package must use the .nro extension.")
                app_folder = safe_homebrew_name(pkg.get("app_name", ""), original_name)
                destination = sd / "switch" / app_folder / original_name
                install_extra_file(
                    package_path, destination, backup_context, sd, jid,
                    f"Installed Homebrew app at {destination.relative_to(sd).as_posix()}.",
                )
                update_job(jid, percent=package_end)
                continue

            stage = work / f"stage_{package_index}"
            extract_zip(package_path, stage, jid, extract_start, extract_end)
            if kind == "firmware":
                firmware_folder = safe_firmware_folder_name(original_name)
                firmware_destination = sd / "firmware" / firmware_folder
                update_job(jid, log=f"Firmware destination: {firmware_destination.relative_to(sd).as_posix()}")
                backup_and_copy(
                    stage,
                    sd,
                    backup_context,
                    jid,
                    label,
                    copy_start,
                    copy_end,
                    destination_root=firmware_destination,
                    clean_destination_root=True,
                )
            else:
                backup_and_copy(stage, sd, backup_context, jid, label, copy_start, copy_end)

            if kind == "atmosphere":
                fusee_target = pkg.get("fusee_target", "none")
                fusee_url = pkg.get("fusee_url", "")
                if fusee_target != "none" and fusee_url:
                    fusee_tmp = work / f"fusee_{package_index}.bin"
                    download_to(fusee_url, fusee_tmp, jid, "fusee.bin", copy_end, package_end)
                    if fusee_target == "hekate":
                        dst = sd / "bootloader" / "payloads" / "fusee.bin"
                    elif fusee_target == "root":
                        dst = sd / "fusee.bin"
                    else:
                        dst = None
                    if dst:
                        install_extra_file(
                            fusee_tmp, dst, backup_context, sd, jid,
                            f"Updated {dst.relative_to(sd).as_posix()} from the same Atmosphère release."
                        )

            if kind == "hekate" and pkg.get("replace_payload_bin"):
                payload = find_hekate_payload(stage)
                if payload:
                    dst = sd / "payload.bin"
                    install_extra_file(
                        payload, dst, backup_context, sd, jid,
                        "Replaced payload.bin in the SD root with the selected Hekate payload."
                    )
                else:
                    update_job(jid, log="No hekate_ctcaer_*.bin file was found in the Hekate package; payload.bin was not changed.")

            update_job(jid, percent=package_end)

        update_job(jid, log="Synchronizing the file system …", percent=97)
        try:
            os.sync()
        except Exception:
            pass
        finish_backup(backup_context, "complete")
        update_job(jid, log="Done. Eject the SD card in Finder before removing it.", percent=100, state="done")
    except Exception as e:
        finish_backup(backup_context, "incomplete")
        update_job(jid, state="error", error=str(e), log=f"ERROR: {e}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        install_lock.release()

def run_restore(jid: str, backup_id: str, sd_root: str):
    if not install_lock.acquire(blocking=False):
        update_job(jid, state="error", error="Another installation or restore is already running.", log="Stopped: the SD card is busy.")
        return
    safety_context = None
    try:
        update_job(jid, state="running", log="Starting backup restore.", percent=1)
        sd = validate_sd_root(sd_root)
        source_path, metadata = load_backup(backup_id)
        items = metadata.get("items", [])
        if not items:
            raise ValueError("This backup contains no recorded changes to restore.")
        safety_context = create_backup_context(sd, [f"State before restoring {metadata.get('name', backup_id)}"], "pre_restore")
        update_job(jid, backup=str(safety_context["path"]), log=f"Created restore safety backup: {safety_context['path'].name}")

        total = len(items)
        for index, item in enumerate(items, start=1):
            relative = safe_relative_path(item.get("path", ""))
            target = sd / relative
            record_before_change(target, sd, safety_context)
            action = item.get("action")
            if action == "replace":
                saved = source_path / "files" / relative
                if not saved.is_file():
                    raise ValueError(f"Backup file is missing: {relative.as_posix()}")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(saved, target)
            elif action == "create":
                if target.exists():
                    if not target.is_file():
                        raise ValueError(f"Expected a file while restoring: {relative.as_posix()}")
                    target.unlink()
            else:
                raise ValueError("Backup contains an unknown restore action.")
            (target.parent / f"._{target.name}").unlink(missing_ok=True)
            if index == 1 or index % 20 == 0 or index == total:
                write_backup_metadata(safety_context)
                update_job(jid, log=f"Restoring: {relative.as_posix()}", percent=progress_between(5, 95, index / total))

        finish_backup(safety_context, "complete")
        metadata["last_restored"] = dt.datetime.now().isoformat(timespec="seconds")
        write_backup_metadata({"path": source_path, "metadata": metadata})
        try:
            os.sync()
        except Exception:
            pass
        update_job(jid, log="Backup restored. A safety backup of the pre-restore state was also created.", percent=100, state="done")
    except Exception as error:
        finish_backup(safety_context, "incomplete")
        update_job(jid, state="error", error=str(error), log=f"ERROR: {error}")
    finally:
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

    def send_binary(self, data: bytes, filename: str):
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f'inline; filename="{filename}"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 1024 * 1024:
            raise ValueError("Invalid request body.")
        return json.loads(self.rfile.read(length).decode("utf-8"))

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
        if path == "/icon.png":
            return self.serve_file(WEB_DIR / "icon.png", "image/png")
        if path == "/api/health":
            return self.send_json({"ok": True, "app": "Switch SD Updater", "version": APP_VERSION, "standalone": IS_STANDALONE})
        if path == "/api/volumes":
            return self.send_json({"volumes": list_volumes()})
        if path == "/api/backups":
            return self.send_json(list_backups())
        if path == "/api/releases":
            try:
                repo = q.get("repo", [""])[0]
                return self.send_json(github_releases(repo))
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)
        if path == "/api/rcm/payload":
            try:
                url = q.get("url", [""])[0]
                payload = download_rcm_payload(url)
                return self.send_binary(payload, Path(urllib.parse.urlparse(url).path).name)
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)
        if path.startswith("/api/jobs/"):
            jid = path.rsplit("/", 1)[-1]
            with jobs_lock:
                job = jobs.get(jid)
                if not job:
                    return self.send_json({"error": "Job not found."}, 404)
                return self.send_json(job)
        self.send_error(404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        path = u.path
        q = urllib.parse.parse_qs(u.query)

        if path == "/api/upload":
            dest = None
            try:
                name = Path(q.get("name", ["package.zip"])[0]).name
                suffix = Path(name).suffix.lower()
                if suffix not in (".zip", ".nro"):
                    raise ValueError("Only ZIP and NRO files are supported.")
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0:
                    raise ValueError("The upload is empty.")
                max_size = 1024 * 1024 * 1024  # 1 GiB
                if length > max_size:
                    raise ValueError("The file is larger than 1 GiB.")
                upload_id = uuid.uuid4().hex + suffix
                dest = UPLOAD_DIR / upload_id
                remaining = length
                with dest.open("wb") as out:
                    while remaining:
                        chunk = self.rfile.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise IOError("The upload was interrupted.")
                        out.write(chunk)
                        remaining -= len(chunk)
                if suffix == ".zip":
                    with zipfile.ZipFile(dest) as zf:
                        safe_zip_members(zf)
                digest = sha256_file(dest)
                return self.send_json({
                    "ok": True,
                    "upload_id": upload_id,
                    "filename": name,
                    "size": length,
                    "sha256": digest,
                })
            except Exception as e:
                if dest:
                    dest.unlink(missing_ok=True)
                return self.send_json({"error": str(e)}, 400)

        if path == "/api/install":
            try:
                spec = self.read_json()
                validate_sd_root(spec.get("sd_root", ""))
                jid = new_job("Switch SD update")
                t = threading.Thread(target=run_install, args=(jid, spec), daemon=True)
                t.start()
                return self.send_json({"ok": True, "job_id": jid})
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)

        if path == "/api/sd/macos-cleanup":
            try:
                body = self.read_json()
                validate_sd_root(body.get("sd_root", ""))
                jid = new_job("Check SD card for macOS metadata")
                threading.Thread(target=run_macos_metadata_cleanup, args=(jid, body["sd_root"]), daemon=True).start()
                return self.send_json({"ok": True, "job_id": jid})
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)

        if path == "/api/backups/open":
            try:
                BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
                subprocess.Popen(["/usr/bin/open", str(BACKUP_ROOT)])
                return self.send_json({"ok": True})
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)

        backup_match = re.fullmatch(r"/api/backups/([^/]+)/(restore|rename)", path)
        if backup_match:
            backup_id = urllib.parse.unquote(backup_match.group(1))
            action = backup_match.group(2)
            try:
                if action == "restore":
                    body = self.read_json()
                    validate_sd_root(body.get("sd_root", ""))
                    load_backup(backup_id)
                    jid = new_job("Restore backup")
                    threading.Thread(target=run_restore, args=(jid, backup_id, body["sd_root"]), daemon=True).start()
                    return self.send_json({"ok": True, "job_id": jid})
                body = self.read_json()
                name = str(body.get("name", "")).strip()
                if not name or len(name) > 120 or any(ord(char) < 32 for char in name):
                    raise ValueError("Enter a backup name between 1 and 120 characters.")
                backup_dir, metadata = load_backup(backup_id)
                metadata["name"] = name
                write_backup_metadata({"path": backup_dir, "metadata": metadata})
                return self.send_json({"ok": True})
            except Exception as e:
                return self.send_json({"error": str(e)}, 400)

        if path == "/api/shutdown":
            if install_lock.locked():
                return self.send_json({"error": "An installation is currently running."}, 409)
            self.send_json({"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        self.send_error(404)

    def do_DELETE(self):
        path = urllib.parse.urlparse(self.path).path
        match = re.fullmatch(r"/api/backups/([^/]+)", path)
        if not match:
            return self.send_error(404)
        if install_lock.locked():
            return self.send_json({"error": "Wait for the current installation or restore to finish."}, 409)
        try:
            target = backup_path(urllib.parse.unquote(match.group(1)))
            shutil.rmtree(target)
            return self.send_json({"ok": True})
        except Exception as e:
            return self.send_json({"error": str(e)}, 400)

def open_browser(port: int):
    time.sleep(0.8)
    url = f"http://{HOST}:{port}/"
    # The RCM Injector needs WebUSB, which Safari does not implement. Prefer a
    # Chromium browser while retaining the default-browser fallback for Macs
    # without Chrome or Edge installed.
    for browser in ("Google Chrome", "Microsoft Edge"):
        try:
            result = subprocess.run(
                ["/usr/bin/open", "-a", browser, url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
            if result.returncode == 0:
                app_log(f"Opened local UI in {browser}.")
                return
        except OSError:
            pass
    app_log("Chrome or Edge was unavailable; opening the local UI in the default browser.")
    webbrowser.open(url)

def create_server():
    last_error = None
    for port in range(PORT, PORT + 31):
        try:
            return ThreadingHTTPServer((HOST, port), Handler), port
        except OSError as error:
            last_error = error
    raise RuntimeError(f"Could not find an available local port between {PORT} and {PORT + 30}: {last_error}")

def main():
    app_log(f"Starting version {APP_VERSION}")
    httpd, port = create_server()
    print("")
    print("Switch SD Updater Web")
    print("=====================")
    print(f"Opening: http://{HOST}:{port}/")
    print("")
    print("Keep this process running while using the web interface.")
    print("Press Ctrl+C to stop the app.")
    print("")
    print(f"Log file: {APP_LOG}")
    print("")
    threading.Thread(target=open_browser, args=(port,), daemon=True).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping …")
    finally:
        httpd.server_close()
        remove_uploaded_files()

if __name__ == "__main__":
    main()
