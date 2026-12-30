"""Config: defaults, validation fallback, deep merge."""

import json
import os
import sys
import tempfile
import unittest

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LIB = os.path.join(_ROOT, "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

import esp32cam.config as config  # noqa: E402


class TestDefaultsWhenNoFile(unittest.TestCase):
    """Config.load() auto-detects /sd/config.json and /config.json; on a
    host those paths do not exist, so load() falls back to DEFAULTS."""

    def test_defaults_when_no_file(self):
        cfg = config.Config()
        cfg.load()
        self.assertEqual(cfg.get("app.mode"), "web")
        self.assertEqual(cfg.get("camera.quality"), 85)
        self.assertIsNone(cfg.get("camera.quality_legacy"))
        self.assertTrue(cfg.get("sd.enabled"))
        self.assertFalse(cfg.get("mqtt.enabled"))


class TestDotNotation(unittest.TestCase):
    def setUp(self):
        self.cfg = config.Config()
        self.cfg._data = config._deep_copy(config.DEFAULTS)

    def test_get_nested(self):
        self.assertEqual(self.cfg.get("wifi.sta.hostname"), "esp32cam")
        self.assertIsNone(self.cfg.get("wifi.sta.does_not_exist"))
        self.assertEqual(self.cfg.get("wifi.sta.does_not_exist", "x"), "x")

    def test_set_creates_path(self):
        self.cfg.set("a.b.c", 7)
        self.assertEqual(self.cfg.get("a.b.c"), 7)

    def test_as_dict_is_a_copy(self):
        d = self.cfg.as_dict()
        d["camera"]["quality"] = 1
        self.assertEqual(self.cfg.get("camera.quality"), 85)


class TestValidation(unittest.TestCase):
    def _load_from(self, data):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh)
        cfg = config.Config()
        cfg.load(path)
        os.unlink(path)
        return cfg

    def test_good_config_merges_over_defaults(self):
        cfg = self._load_from({"app": {"mode": "video"},
                               "camera": {"quality": 50}})
        self.assertEqual(cfg.get("app.mode"), "video")
        self.assertEqual(cfg.get("camera.quality"), 50)
        self.assertEqual(cfg.get("camera.brightness"), 0)  # default retained

    def test_bad_quality_falls_back_to_defaults(self):
        # v2 raised ConfigError out of load() and bricked the boot
        cfg = self._load_from({"camera": {"quality": 150}})
        self.assertEqual(cfg.get("camera.quality"),
                         config.DEFAULTS["camera"]["quality"])
        self.assertEqual(cfg.get("app.mode"),
                         config.DEFAULTS["app"]["mode"])

    def test_bad_legacy_quality_falls_back(self):
        cfg = self._load_from({"camera": {"quality_legacy": 200}})
        self.assertIsNone(cfg.get("camera.quality_legacy"))

    def test_invalid_json_falls_back(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as fh:
            fh.write("{not json")
        cfg = config.Config()
        cfg.load(path)
        os.unlink(path)
        self.assertEqual(cfg.get("app.mode"), "web")


    def test_non_object_json_root_uses_defaults(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w") as fh:
            json.dump(["not", "an", "object"], fh)
        cfg = config.Config()
        cfg.load(path)
        os.unlink(path)
        self.assertEqual(cfg.get("app.mode"), "web")

    def test_wrong_nested_type_is_repaired(self):
        cfg = self._load_from({"wifi": "broken", "camera": {"quality_legacy": "bad"}})
        self.assertEqual(cfg.get("wifi.mode"), config.DEFAULTS["wifi"]["mode"])
        self.assertIsNone(cfg.get("camera.quality_legacy"))

    def test_bad_numeric_string_does_not_escape_validation(self):
        cfg = self._load_from({"timelapse": {"interval_seconds": "often"}})
        self.assertEqual(cfg.get("timelapse.interval_seconds"),
                         config.DEFAULTS["timelapse"]["interval_seconds"])

    def test_one_bad_value_keeps_everything_else(self):
        cfg = self._load_from({"camera": {"quality": 101},
                               "wifi": {"sta": {"ssid": "home"}},
                               "auth": {"password_hash": "ab"}})
        self.assertEqual(cfg.get("camera.quality"), 85)
        self.assertEqual(cfg.get("wifi.sta.ssid"), "home")
        self.assertEqual(cfg.get("auth.password_hash"), "ab")

    def test_half_hour_timezone_is_kept(self):
        cfg = self._load_from({"ntp": {"timezone_offset": 5.5}})
        self.assertEqual(cfg.get("ntp.timezone_offset"), 5.5)

    def test_old_motion_threshold_is_replaced(self):
        cfg = self._load_from({"motion": {"threshold": 1500}})
        self.assertEqual(cfg.get("motion.threshold"), 5.0)

    def test_damaged_file_uses_backup_or_is_flagged(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/config.json"
            with open(path, "w") as fh:
                fh.write("{half")
            cfg = config.Config()
            cfg.load(path)
            self.assertTrue(cfg.corrupt)
            with open(path + ".bak", "w") as fh:
                json.dump({"wifi": {"sta": {"ssid": "home"}}}, fh)
            cfg.load(path)
            self.assertFalse(cfg.corrupt)
            self.assertEqual(cfg.get("wifi.sta.ssid"), "home")


class TestDefaults(unittest.TestCase):
    def test_no_dead_sections(self):
        # v2 shipped a power/ota schema nothing ever read
        for dead in ("power", "ota"):
            self.assertNotIn(dead, config.DEFAULTS)

    def test_used_sections_present(self):
        for section in ("app", "wifi", "camera", "led", "httpd", "mqtt",
                        "webhook", "sd", "battery", "doorbell",
                        "tank_monitor", "motion", "timelapse", "ntp"):
            self.assertIn(section, config.DEFAULTS)

    def test_app_modes_cover_launcher(self):
        import esp32cam.config
        launcher_modes = {"streamer", "streamer_async", "video", "doorbell",
                          "motion", "timelapse", "tank_monitor", "setup"}
        self.assertTrue(launcher_modes.issubset(set(config.APP_MODES)))


class TestDeepMerge(unittest.TestCase):
    def test_nested_merge(self):
        base = {"a": {"x": 1, "y": 2}, "b": 3}
        over = {"a": {"y": 9}}
        merged = config._deep_merge(base, over)
        self.assertEqual(merged, {"a": {"x": 1, "y": 9}, "b": 3})

    def test_override_replaces_scalars(self):
        self.assertEqual(config._deep_merge({"a": 1}, {"a": {"x": 2}}),
                         {"a": {"x": 2}})


if __name__ == "__main__":
    unittest.main()
