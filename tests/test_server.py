import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import server


class RepositoryParsingTests(unittest.TestCase):
    def test_accepts_repository_and_release_urls(self):
        self.assertEqual(server.safe_repo("https://github.com/Atmosphere-NX/Atmosphere/releases"), "Atmosphere-NX/Atmosphere")
        self.assertEqual(server.safe_repo("https://github.com/CTCaer/hekate/releases/tag/v6.5.3"), "CTCaer/hekate")

    def test_rejects_incomplete_repository(self):
        with self.assertRaises(ValueError):
            server.safe_repo("Atmosphere-NX")


class RcmPayloadTests(unittest.TestCase):
    def test_accepts_official_hekate_and_fusee_payload_urls(self):
        hekate = "https://github.com/CTCaer/hekate/releases/download/v6.5.3/hekate_ctcaer_6.5.3.bin"
        fusee = "https://github.com/Atmosphere-NX/Atmosphere/releases/download/1.9.0/fusee.bin"
        self.assertEqual(server.approved_rcm_payload_url(hekate), hekate)
        self.assertEqual(server.approved_rcm_payload_url(fusee), fusee)

    def test_rejects_non_official_payload_urls(self):
        with self.assertRaises(ValueError):
            server.approved_rcm_payload_url("https://example.com/payload.bin")
        with self.assertRaises(ValueError):
            server.approved_rcm_payload_url("https://github.com/other/project/releases/download/v1/payload.bin")


class ZipSafetyTests(unittest.TestCase):
    def test_rejects_path_traversal(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("../outside.txt", "unsafe")
        archive.seek(0)
        with zipfile.ZipFile(archive) as source:
            with self.assertRaises(ValueError):
                server.safe_zip_members(source)

    def test_unwraps_package_folder_with_sd_markers(self):
        with tempfile.TemporaryDirectory() as directory:
            stage = Path(directory) / "stage"
            package_file = stage / "release" / "atmosphere" / "package.txt"
            package_file.parent.mkdir(parents=True)
            package_file.write_text("package", encoding="utf-8")
            server.maybe_unwrap_stage(stage, server.new_job("test"))
            self.assertEqual((stage / "atmosphere" / "package.txt").read_text(), "package")


class BackupAndCopyTests(unittest.TestCase):
    def test_update_is_additive_and_backup_tracks_replaced_and_created_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage, sd, backup_root = root / "stage", root / "sd", root / "backups"
            (stage / "bootloader").mkdir(parents=True)
            (stage / "switch" / "new-app").mkdir(parents=True)
            (sd / "bootloader").mkdir(parents=True)
            (sd / "switch" / "other-app").mkdir(parents=True)
            (stage / "bootloader" / "update.bin").write_bytes(b"new")
            (stage / "switch" / "new-app" / "app.nro").write_bytes(b"new-app")
            (sd / "bootloader" / "update.bin").write_bytes(b"old")
            (sd / "bootloader" / "custom.ini").write_text("keep me")
            (sd / "switch" / "other-app" / "other.nro").write_bytes(b"keep me")
            (sd / "bootloader" / "._update.bin").write_bytes(b"metadata")

            with patch.object(server, "BACKUP_ROOT", backup_root):
                backup_root.mkdir()
                context = server.create_backup_context(sd, ["Test package"])
                server.backup_and_copy(stage, sd, context, server.new_job("test"), "Test package")
                server.finish_backup(context, "complete")
                metadata = json.loads((context["path"] / "metadata.json").read_text())

            self.assertEqual((sd / "bootloader" / "update.bin").read_bytes(), b"new")
            self.assertEqual((context["path"] / "files" / "bootloader" / "update.bin").read_bytes(), b"old")
            self.assertEqual((sd / "bootloader" / "custom.ini").read_text(), "keep me")
            self.assertEqual((sd / "switch" / "other-app" / "other.nro").read_bytes(), b"keep me")
            self.assertFalse((sd / "bootloader" / "._update.bin").exists())
            self.assertRegex(context["path"].name, r"^backup-\d{2}\.\d{2}\.\d{4}-\d{2}\.\d{2}\.\d{2}$")
            actions = {item["path"]: item["action"] for item in metadata["items"]}
            self.assertEqual(actions["bootloader/update.bin"], "replace")
            self.assertEqual(actions["switch/new-app/app.nro"], "create")

    def test_restore_reverts_touched_files_and_preserves_unrelated_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sd, backup_root = root / "sd", root / "backups"
            (sd / "bootloader").mkdir(parents=True)
            (sd / "bootloader" / "updated.bin").write_bytes(b"before")
            (sd / "bootloader" / "unrelated.ini").write_text("preserve")

            with patch.object(server, "BACKUP_ROOT", backup_root), patch.object(server, "validate_sd_root", return_value=sd):
                backup_root.mkdir()
                context = server.create_backup_context(sd, ["Update"])
                server.record_before_change(sd / "bootloader" / "updated.bin", sd, context)
                server.record_before_change(sd / "switch" / "new-app" / "new.nro", sd, context)
                (sd / "bootloader" / "updated.bin").write_bytes(b"after")
                (sd / "switch" / "new-app").mkdir(parents=True)
                (sd / "switch" / "new-app" / "new.nro").write_bytes(b"introduced")
                server.finish_backup(context, "complete")
                job_id = server.new_job("restore")
                server.run_restore(job_id, context["path"].name, str(sd))

            self.assertEqual((sd / "bootloader" / "updated.bin").read_bytes(), b"before")
            self.assertFalse((sd / "switch" / "new-app" / "new.nro").exists())
            self.assertEqual((sd / "bootloader" / "unrelated.ini").read_text(), "preserve")
            self.assertEqual(server.jobs[job_id]["state"], "done")
            self.assertEqual(len([path for path in backup_root.iterdir() if path.is_dir()]), 2)


class MacosMetadataCleanupTests(unittest.TestCase):
    def test_cleanup_removes_only_finder_metadata_and_creates_restorable_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sd, backup_root = root / "sd", root / "backups"
            (sd / "atmosphere" / "contents").mkdir(parents=True)
            (sd / ".DS_Store").write_bytes(b"finder")
            (sd / "atmosphere" / "contents" / "._exosphere.ini").write_bytes(b"appledouble")
            (sd / "atmosphere" / "contents" / ".config").write_bytes(b"keep")
            (sd / "atmosphere" / "contents" / "exosphere.ini").write_bytes(b"keep")

            with patch.object(server, "BACKUP_ROOT", backup_root), patch.object(server, "validate_sd_root", return_value=sd):
                backup_root.mkdir()
                job_id = server.new_job("macOS metadata cleanup")
                server.run_macos_metadata_cleanup(job_id, str(sd))
                backup = next(path for path in backup_root.iterdir() if path.is_dir())
                metadata = json.loads((backup / "metadata.json").read_text(encoding="utf-8"))

                self.assertFalse((sd / ".DS_Store").exists())
                self.assertFalse((sd / "atmosphere" / "contents" / "._exosphere.ini").exists())
                restore_job_id = server.new_job("restore macOS metadata cleanup")
                server.run_restore(restore_job_id, backup.name, str(sd))

            self.assertEqual((sd / ".DS_Store").read_bytes(), b"finder")
            self.assertEqual((sd / "atmosphere" / "contents" / "._exosphere.ini").read_bytes(), b"appledouble")
            self.assertEqual((sd / "atmosphere" / "contents" / ".config").read_bytes(), b"keep")
            self.assertEqual((sd / "atmosphere" / "contents" / "exosphere.ini").read_bytes(), b"keep")
            self.assertEqual(server.jobs[job_id]["state"], "done")
            self.assertEqual(server.jobs[restore_job_id]["state"], "done")
            self.assertEqual(server.jobs[job_id]["result"], {"removed_metadata_files": 2})
            self.assertEqual(metadata["reason"], "metadata_cleanup")
            self.assertEqual({item["path"] for item in metadata["items"]}, {".DS_Store", "atmosphere/contents/._exosphere.ini"})

    def test_cleanup_skips_backup_when_no_finder_metadata_exists(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sd, backup_root = root / "sd", root / "backups"
            sd.mkdir()
            (sd / ".switch-config").write_text("keep", encoding="utf-8")

            with patch.object(server, "BACKUP_ROOT", backup_root), patch.object(server, "validate_sd_root", return_value=sd):
                backup_root.mkdir()
                job_id = server.new_job("macOS metadata cleanup")
                server.run_macos_metadata_cleanup(job_id, str(sd))

            self.assertEqual((sd / ".switch-config").read_text(encoding="utf-8"), "keep")
            self.assertEqual(list(backup_root.iterdir()), [])
            self.assertEqual(server.jobs[job_id]["state"], "done")
            self.assertEqual(server.jobs[job_id]["result"], {"removed_metadata_files": 0})


class HomebrewTests(unittest.TestCase):
    def test_homebrew_folder_name_is_sanitized(self):
        self.assertEqual(server.safe_homebrew_name("My Useful App", "app.nro"), "My-Useful-App")
        self.assertEqual(server.safe_homebrew_name("", "app.nro"), "app")

    def test_local_nro_is_installed_in_switch_app_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sd, upload_root, backup_root = root / "sd", root / "uploads", root / "backups"
            sd.mkdir(); upload_root.mkdir(); backup_root.mkdir()
            (sd / "switch" / "existing-app").mkdir(parents=True)
            (sd / "switch" / "existing-app" / "keep.nro").write_bytes(b"keep")
            upload_id = "test-upload.nro"
            (upload_root / upload_id).write_bytes(b"homebrew")
            spec = {
                "sd_root": str(sd),
                "create_backup": True,
                "packages": [{
                    "kind": "homebrew", "label": "Homebrew test", "file_type": "nro",
                    "filename": "test.nro", "upload_id": upload_id, "app_name": "My App",
                }],
            }
            with patch.object(server, "UPLOAD_DIR", upload_root), patch.object(server, "BACKUP_ROOT", backup_root), patch.object(server, "validate_sd_root", return_value=sd):
                job_id = server.new_job("homebrew")
                server.run_install(job_id, spec)

            self.assertEqual((sd / "switch" / "My-App" / "test.nro").read_bytes(), b"homebrew")
            self.assertEqual((sd / "switch" / "existing-app" / "keep.nro").read_bytes(), b"keep")
            self.assertEqual(server.jobs[job_id]["state"], "done")


class FirmwareArchiveTests(unittest.TestCase):
    def test_firmware_zip_is_extracted_to_its_own_clean_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sd, upload_root, backup_root = root / "sd", root / "uploads", root / "backups"
            sd.mkdir(); upload_root.mkdir(); backup_root.mkdir()
            upload_id = "firmware-20.1.0.zip"
            with zipfile.ZipFile(upload_root / upload_id, "w") as archive:
                archive.writestr("firmware/package1.nca", b"firmware-data")
                archive.writestr("firmware/.DS_Store", b"finder")
                archive.writestr("firmware/._package1.nca", b"appledouble")
            destination = sd / "firmware" / "firmware-20.1.0"
            destination.mkdir(parents=True)
            (destination / ".DS_Store").write_bytes(b"old finder data")

            spec = {
                "sd_root": str(sd),
                "create_backup": True,
                "packages": [{
                    "kind": "firmware", "label": "Firmware archive — firmware-20.1.0.zip",
                    "file_type": "zip", "filename": "firmware-20.1.0.zip", "upload_id": upload_id,
                }],
            }
            with patch.object(server, "UPLOAD_DIR", upload_root), patch.object(server, "BACKUP_ROOT", backup_root), patch.object(server, "validate_sd_root", return_value=sd):
                job_id = server.new_job("firmware")
                server.run_install(job_id, spec)

            self.assertEqual((destination / "firmware" / "package1.nca").read_bytes(), b"firmware-data")
            self.assertFalse((destination / ".DS_Store").exists())
            self.assertFalse((destination / "firmware" / ".DS_Store").exists())
            self.assertFalse((destination / "firmware" / "._package1.nca").exists())
            self.assertEqual(server.jobs[job_id]["state"], "done")


if __name__ == "__main__":
    unittest.main()
