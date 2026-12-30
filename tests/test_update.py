"""Install and automatic rollback, on a temporary "device" folder."""
import os
import sys
import tempfile
import unittest

from tests import ROOT
from esp32cam import update

sys.path.insert(0, ROOT)
import boot  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)


def read(path):
    with open(path) as handle:
        return handle.read()


class TestUpdate(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = self.dir.name

    def tearDown(self):
        self.dir.cleanup()

    def install_old(self):
        for path in update.REQUIRED:
            write(self.root + "/" + path, "old")

    def upload(self):
        update.begin(self.root)
        for path in update.REQUIRED:
            update.add_file(path, b"new", self.root)
        update.apply(self.root)

    def test_healthy_update_is_kept(self):
        self.install_old()
        self.upload()
        self.assertEqual(boot.check_update(self.root), "trial")
        update.confirm(self.root)
        self.assertEqual(boot.check_update(self.root), "none")
        self.assertEqual(read(self.root + "/apps/web_app.py"), "new")

    def test_update_that_does_not_start_is_rolled_back(self):
        self.install_old()
        self.upload()
        boot.check_update(self.root)
        self.assertEqual(boot.check_update(self.root), "restored")
        for path in update.REQUIRED:
            self.assertEqual(read(self.root + "/" + path), "old")

    def test_power_cut_during_the_swap_is_undone(self):
        self.install_old()
        real, calls = os.rename, []

        def rename(a, b):
            calls.append(a)
            if len(calls) == 3:
                raise OSError("power cut")
            real(a, b)

        update.os.rename = rename
        try:
            with self.assertRaises(OSError):
                self.upload()
        finally:
            update.os.rename = real
        self.assertEqual(boot.check_update(self.root), "restored")
        for path in update.REQUIRED:
            self.assertEqual(read(self.root + "/" + path), "old")

    def test_power_cut_during_the_restore_keeps_the_restored_code(self):
        self.install_old()
        self.upload()
        boot.check_update(self.root)
        real, calls = os.rename, []

        def rename(a, b):
            calls.append(a)
            if len(calls) == 2:
                raise OSError("power cut")
            real(a, b)

        boot.os.rename = rename
        try:
            with self.assertRaises(OSError):
                boot.check_update(self.root)
        finally:
            boot.os.rename = real
        boot.check_update(self.root)
        for path in update.REQUIRED:
            self.assertEqual(read(self.root + "/" + path), "old")

    def test_rollback_to_code_that_was_in_firmware(self):
        self.upload()
        boot.check_update(self.root)
        boot.check_update(self.root)
        self.assertFalse(update.exists(self.root + "/apps"))

    def test_incomplete_or_foreign_files_are_refused(self):
        self.install_old()
        update.begin(self.root)
        for bad in ("boot.py", "main.py", "config.json", "apps/../boot.py",
                    "lib/other/x.py", "apps/x.txt"):
            with self.assertRaises(ValueError, msg=bad):
                update.add_file(bad, b"x", self.root)
        with self.assertRaises(ValueError):
            update.apply(self.root)
        self.assertEqual(read(self.root + "/apps/web_app.py"), "old")

    def test_required_files_exist_in_this_release(self):
        for path in update.REQUIRED:
            self.assertTrue(os.path.exists(os.path.join(ROOT, path)), path)


if __name__ == "__main__":
    unittest.main()
