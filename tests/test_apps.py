"""Apps and launcher, with stand-ins for the device-only modules."""
import ast
import os
import random
import sys
import tempfile
import types
import unittest
from unittest import mock

from tests import make_config, ROOT

_machine = types.ModuleType("machine")
_machine.Pin = mock.MagicMock()
_machine.PWM = mock.MagicMock()
_machine.ADC = mock.MagicMock()
_machine.deepsleep = mock.MagicMock()
_network = types.ModuleType("network")
_network.WLAN = mock.MagicMock()
_network.STA_IF, _network.AP_IF = 0, 1
sys.modules.setdefault("machine", _machine)
sys.modules.setdefault("network", _network)
sys.path.insert(0, ROOT)

from apps import doorbell_app, launcher as main, tank_app, timelapse_app, web_app  # noqa
from esp32cam import dns, vision  # noqa: E402


def frame(noise=0, shift=0, block=False):
    """A 160x120 RGB565 gradient with optional noise, light change, object."""
    out = bytearray()
    for y in range(120):
        for x in range(160):
            v = 40 + x // 2 + y // 2 + shift + random.randint(-noise, noise)
            if block and 40 <= x < 90 and 30 <= y < 90:
                v = 230
            v = max(0, min(255, v))
            pixel = ((v >> 3) << 11) | ((v >> 2) << 5) | (v >> 3)
            out += pixel.to_bytes(2, "big")
    return bytes(out)


def score(a, b, ignore=""):
    pick = lambda f: vision.samples_from_rgb565(f, 160, 120)
    return vision.changed_percent(pick(a), pick(b), 40, ignore)


class TestMotionScore(unittest.TestCase):
    def setUp(self):
        random.seed(1)

    def test_noise_and_light_changes_are_not_motion(self):
        self.assertLess(score(frame(noise=6), frame(noise=6)), 1)
        self.assertLess(score(frame(), frame(shift=30)), 5)

    def test_object_is_motion_unless_its_zones_are_ignored(self):
        before, after = frame(noise=3), frame(noise=3, block=True)
        self.assertGreater(score(before, after), 5)
        ignore = "".join("1" if 1 <= n % 8 <= 4 and 1 <= n // 8 <= 4 else "0"
                         for n in range(48))
        self.assertLess(score(before, after, ignore), 1)

    def test_decode_sizes_are_valid_for_the_decoder(self):
        for name, (width, height) in vision._SIZES.items():
            w, h = vision.decode_size(name)
            self.assertEqual((w % 8, h % 8), (0, 0), name)
            self.assertTrue(width / 8 <= w <= width, name)
            self.assertTrue(height / 8 <= h <= height, name)

    def test_detector_with_a_decoder(self):
        decoder = mock.MagicMock()
        decoder.decode.side_effect = lambda data: data
        with mock.patch.object(vision, "_jpeg") as module:
            module.Decoder.return_value = decoder
            detector = vision.Detector("VGA")
        self.assertEqual(detector.update(frame()), 0.0)
        self.assertGreater(detector.update(frame(block=True)), 5)
        self.assertTrue(detector.precise)


class TestDoorbell(unittest.TestCase):
    def test_photos_are_taken_before_networking(self):
        order = []
        camera = mock.MagicMock()
        camera.capture_fresh.side_effect = lambda **k: order.append("photo") or b"jpg"
        camera.capture.return_value = b"jpg"
        courier = mock.MagicMock()
        courier.deliver.side_effect = lambda: order.append("send")
        with mock.patch.object(doorbell_app, "init_camera", return_value=camera), \
                mock.patch.object(doorbell_app, "make_led"), \
                mock.patch.object(doorbell_app, "Courier", return_value=courier):
            doorbell_app.run(make_config(tempfile.mkdtemp()))
        self.assertEqual(order, ["photo", "send"])
        self.assertEqual(len(courier.alerts.emit.call_args[0][1]), 3)
        _machine.deepsleep.assert_called()


class TestLauncher(unittest.TestCase):
    def setUp(self):
        self.cfg = make_config(tempfile.mkdtemp())

    def test_modes(self):
        for name in ("web", "streamer", "streamer_async", "video", "setup"):
            self.cfg.set("app.mode", name)
            self.assertEqual(main.choose_mode(self.cfg), "web")
        self.cfg.set("app.mode", "doorbell")
        self.cfg.set("wifi.sta.ssid", "home")
        self.assertEqual(main.choose_mode(self.cfg), "web")  # USB doorbell
        self.cfg.set("wifi.sta.ssid", "")
        self.cfg.set("doorbell.power", "battery")
        self.assertEqual(main.choose_mode(self.cfg), "web")  # no Wi-Fi yet
        self.cfg.set("wifi.sta.ssid", "home")
        self.assertEqual(main.choose_mode(self.cfg), "doorbell")


class TestCaptiveDNS(unittest.TestCase):
    def test_answers_a_but_not_aaaa(self):
        name = b"\x07example\x03com\x00"
        query = b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00" + name
        a = dns.build_response(query + b"\x00\x01\x00\x01", "192.168.4.1")
        self.assertTrue(a.endswith(bytes([192, 168, 4, 1])))
        aaaa = dns.build_response(query + b"\x00\x1c\x00\x01", "192.168.4.1")
        self.assertEqual(aaaa[6:8], b"\x00\x00")
        self.assertIsNone(dns.build_response(b"junk", "192.168.4.1"))


class TestMicroPythonCompatibility(unittest.TestCase):
    """CPython accepts these; MicroPython does not have them."""

    BANNED = {"isalnum", "casefold", "zfill", "ljust", "rjust", "title",
              "capitalize", "splitlines", "expandtabs", "strftime",
              "removeprefix", "removesuffix"}

    def test_no_cpython_only_methods(self):
        bad = []
        for folder in ("apps", "lib"):
            for base, _, files in os.walk(os.path.join(ROOT, folder)):
                for name in files:
                    if not name.endswith(".py"):
                        continue
                    with open(os.path.join(base, name), encoding="utf-8") as handle:
                        tree = ast.parse(handle.read())
                    for node in ast.walk(tree):
                        if (isinstance(node, ast.Call)
                                and isinstance(node.func, ast.Attribute)
                                and node.func.attr in self.BANNED):
                            bad.append((name, node.lineno, node.func.attr))
                        if (isinstance(node, ast.Call)
                                and isinstance(node.func, ast.Attribute)
                                and node.func.attr in ("startswith", "endswith")
                                and node.args and isinstance(node.args[0], ast.Tuple)):
                            bad.append((name, node.lineno, "tuple argument"))
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
