"""Static checks: everything parses, no duplicate files, docs present."""

import ast
import json
import os
import sys
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LIB = os.path.join(_ROOT, "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

SRC_DIRS = ("apps", "lib", "tools", "tests", os.path.join(".github", ""))


def repo_py_files():
    out = []
    for base, dirs, files in os.walk(_ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for f in files:
            if f.endswith(".py"):
                out.append(os.path.join(base, f))
    return sorted(out)


class TestSyntax(unittest.TestCase):
    def test_every_py_file_parses(self):
        errors = []
        for path in repo_py_files():
            with open(path, "rb") as fh:
                try:
                    ast.parse(fh.read().decode("utf-8"))
                except SyntaxError as e:
                    errors.append("%s: %s" % (os.path.relpath(path, _ROOT), e))
        self.assertEqual(errors, [])

    def test_compiles(self):
        import py_compile
        for path in repo_py_files():
            py_compile.compile(path, doraise=True)


class TestNoDuplicates(unittest.TestCase):
    """Regression guard: the previous release shipped identical files
    under different names and a broken draft at the repo root."""

    def test_no_identical_files(self):
        seen = {}
        dupes = []
        for path in repo_py_files():
            rel = os.path.relpath(path, _ROOT)
            with open(path, "rb") as fh:
                content = fh.read()
            if content in seen:
                dupes.append("%s == %s" % (rel, seen[content]))
            else:
                seen[content] = rel
        self.assertEqual(dupes, [])

    def test_known_dead_files_are_gone(self):
        for name in ("video_app.py", "test_camera_constructors.py",
                     "check_camera_api.py", "test_async_camera.py",
                     "streamer_async_app.py", "camera_asyncbkpalternate.py"):
            self.assertFalse(
                os.path.exists(os.path.join(_ROOT, name)),
                "%s should not exist at the repo root" % name)


class TestDocsAndConfig(unittest.TestCase):
    def test_documentation_files_exist(self):
        for name in ("README.md", "INSTALL.md", "ARCHITECTURE.md",
                     "FILE_STRUCTURE.md", "KNOWN_ISSUES.md",
                     "CONFIGURATION.md", "SECURITY.md", "CONTRIBUTING.md",
                     "CHANGELOG.md", "LICENSE"):
            self.assertTrue(os.path.exists(os.path.join(_ROOT, name)),
                            "%s missing" % name)

    def test_license_is_gpl3(self):
        with open(os.path.join(_ROOT, "LICENSE"), encoding="utf-8") as fh:
            head = fh.read(200)
        self.assertIn("GNU GENERAL PUBLIC LICENSE", head)
        self.assertIn("Version 3", head)

    def test_docs_have_no_stray_markdown_fences(self):
        # the previous release wrapped whole documents in ```markdown
        for name in ("README.md", "INSTALL.md", "ARCHITECTURE.md",
                     "FILE_STRUCTURE.md", "KNOWN_ISSUES.md",
                     "CONFIGURATION.md", "SECURITY.md", "CONTRIBUTING.md",
                     "CHANGELOG.md"):
            with open(os.path.join(_ROOT, name), encoding="utf-8") as fh:
                lines = [l for l in fh.read().splitlines() if l.strip()]
            self.assertFalse(lines[0].startswith("```"),
                             "%s starts with a code fence" % name)

    def test_example_config_is_valid_and_has_no_secrets(self):
        from esp32cam.config import _valid, DEFAULTS
        with open(os.path.join(_ROOT, "config.example.json"), encoding="utf-8") as fh:
            example = json.load(fh)
        for section, values in example.items():
            for key, value in values.items():
                if not isinstance(value, dict):
                    self.assertTrue(_valid(section + "." + key, value,
                                           DEFAULTS[section][key]), key)
        self.assertEqual(example["wifi"]["sta"]["ssid"], "")
        self.assertEqual(example["wifi"]["sta"]["password"], "")
        self.assertFalse(os.path.exists(os.path.join(_ROOT, "config.json")),
                         "do not commit a real config.json")

    def test_ci_workflow_exists(self):
        path = os.path.join(_ROOT, ".github", "workflows", "static-tests.yml")
        self.assertTrue(os.path.exists(path))


class TestHostImports(unittest.TestCase):
    """Modules that must import WITHOUT the device firmware present."""

    def test_safe_modules_import(self):
        import esp32cam                       # noqa: F401
        import esp32cam.camera                # noqa: F401
        import esp32cam.camera_async          # noqa: F401
        import esp32cam.config                # noqa: F401
        import esp32cam.log                   # noqa: F401
        import esp32cam.mqtt                  # noqa: F401
        import esp32cam.ntp                   # noqa: F401
        import esp32cam.utils                 # noqa: F401
        import esp32cam.alerts                # noqa: F401
        import esp32cam.sd                    # noqa: F401
        import esp32cam.httpd                 # noqa: F401
        import esp32cam.ha_discovery          # noqa: F401

    def test_camera_module_imports_without_firmware(self):
        # The v2 bug: FRAME_SIZES referenced FrameSize after a failed
        # import -> NameError. It must import cleanly instead.
        import esp32cam.camera as camera
        self.assertFalse(camera.NEW_API_AVAILABLE)
        self.assertEqual(camera.FRAME_SIZES, {})

    def test_camera_async_module_imports_without_firmware(self):
        import esp32cam.camera_async as ca
        self.assertFalse(ca.NATIVE_ASYNC_AVAILABLE)
        self.assertFalse(getattr(ca, "SYNC_AVAILABLE", False))


if __name__ == "__main__":
    unittest.main()
