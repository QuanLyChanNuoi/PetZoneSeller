"""Test v2.3.0: đổi tên PetZoneSeller + chuyển dữ liệu thư mục cũ."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from goseller_mien_phi import db as dbmod  # noqa: E402
from goseller_mien_phi.db import Database, migrate_legacy_data_dir  # noqa: E402


def _legacy_tree(root: Path) -> Path:
    legacy = root / "GoSellerMienPhi"
    (legacy / "profiles" / "shop-1").mkdir(parents=True)
    (legacy / "profiles" / "shop-2").mkdir(parents=True)
    (legacy / "data.db").write_bytes(b"old-db")
    (legacy / "groq_key.bin").write_bytes(b"encrypted-key")
    (legacy / "profiles" / "shop-1" / "Cookies").write_bytes(b"c1")
    (legacy / "profiles" / "shop-2" / "Cookies").write_bytes(b"c2")
    return legacy


class RenameMigrationTests(unittest.TestCase):
    def test_app_dir_name_is_petzoneseller(self):
        self.assertEqual(dbmod.APP_NAME, "PetZoneSeller")
        self.assertEqual(dbmod.APP_DIR_NAME, "PetZoneSeller")
        self.assertEqual(dbmod.LEGACY_APP_DIR_NAME, "GoSellerMienPhi")

    def test_copies_db_key_profiles_and_keeps_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = _legacy_tree(root)
            new = root / "PetZoneSeller"
            copied = migrate_legacy_data_dir(new, legacy)
            self.assertEqual((new / "data.db").read_bytes(), b"old-db")
            self.assertEqual((new / "groq_key.bin").read_bytes(),
                             b"encrypted-key")
            self.assertEqual(
                (new / "profiles" / "shop-1" / "Cookies").read_bytes(),
                b"c1")
            self.assertEqual(
                (new / "profiles" / "shop-2" / "Cookies").read_bytes(),
                b"c2")
            self.assertTrue(copied)
            # Thư mục cũ không bị xóa/sửa.
            self.assertEqual((legacy / "data.db").read_bytes(), b"old-db")
            self.assertTrue(
                (legacy / "profiles" / "shop-1" / "Cookies").exists())

    def test_does_not_overwrite_existing_new_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = _legacy_tree(root)
            new = root / "PetZoneSeller"
            (new / "profiles" / "shop-1").mkdir(parents=True)
            (new / "data.db").write_bytes(b"new-db")
            (new / "profiles" / "shop-1" / "Cookies").write_bytes(b"new")
            migrate_legacy_data_dir(new, legacy)
            self.assertEqual((new / "data.db").read_bytes(), b"new-db")
            self.assertEqual(
                (new / "profiles" / "shop-1" / "Cookies").read_bytes(),
                b"new")
            # Mục còn thiếu vẫn được bổ sung.
            self.assertEqual((new / "groq_key.bin").read_bytes(),
                             b"encrypted-key")
            self.assertEqual(
                (new / "profiles" / "shop-2" / "Cookies").read_bytes(),
                b"c2")

    def test_empty_new_db_file_is_replaced_by_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = _legacy_tree(root)
            new = root / "PetZoneSeller"
            new.mkdir()
            (new / "data.db").write_bytes(b"")
            migrate_legacy_data_dir(new, legacy)
            self.assertEqual((new / "data.db").read_bytes(), b"old-db")

    def test_no_legacy_dir_is_noop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            copied = migrate_legacy_data_dir(
                root / "PetZoneSeller", root / "GoSellerMienPhi")
            self.assertEqual(copied, [])

    def test_idempotent_second_run_copies_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = _legacy_tree(root)
            new = root / "PetZoneSeller"
            migrate_legacy_data_dir(new, legacy)
            self.assertEqual(migrate_legacy_data_dir(new, legacy), [])

    def test_default_data_dir_frozen_migrates_from_appdata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _legacy_tree(root)
            env = {"APPDATA": str(root)}
            env.pop("PETZONESELLER_DATA_DIR", None)
            env.pop("GOSELLER_DATA_DIR", None)
            with mock.patch.dict(os.environ, env, clear=False), \
                    mock.patch.object(sys, "frozen", True, create=True):
                os.environ.pop("PETZONESELLER_DATA_DIR", None)
                os.environ.pop("GOSELLER_DATA_DIR", None)
                result = dbmod.default_data_dir()
            self.assertEqual(result, root / "PetZoneSeller")
            self.assertEqual((result / "data.db").read_bytes(), b"old-db")
            self.assertTrue((result / "groq_key.bin").exists())

    def test_env_override_new_and_legacy_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(
                    os.environ, {"PETZONESELLER_DATA_DIR": tmp}):
                self.assertEqual(dbmod.default_data_dir(), Path(tmp))
            env = {"GOSELLER_DATA_DIR": tmp}
            with mock.patch.dict(os.environ, env, clear=False):
                os.environ.pop("PETZONESELLER_DATA_DIR", None)
                self.assertEqual(dbmod.default_data_dir(), Path(tmp))

    def test_backup_app_name_and_old_backup_still_restores(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Database(Path(tmp) / "data.db")
            try:
                self.assertEqual(database.backup_dict()["app"],
                                 "PetZoneSeller")
                # Sao lưu cũ (app=GoSellerMienPhi) vẫn khôi phục được.
                old = database.backup_dict()
                old["app"] = "GoSellerMienPhi"
                import json
                counts = database.restore_json(
                    json.dumps(old, ensure_ascii=False))
                self.assertIn("shops", counts)
            finally:
                database.close()


if __name__ == "__main__":
    unittest.main()
