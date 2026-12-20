"""Capability-driven static device controls (no live Govee calls)."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from light_engine.launchpad import Board

POWER = "devices.capabilities.on_off"
RANGE = "devices.capabilities.range"
COLOR = "devices.capabilities.color_setting"
SEGMENT = "devices.capabilities.segment_color_setting"
SCENE = "devices.capabilities.dynamic_scene"


class DeviceControlTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.client = Mock()
        self.client.get_devices.return_value = ([
            {"device": "abc", "sku": "H61D5", "deviceName": "Rope",
             "capabilities": [
                 {"type": POWER, "instance": "powerSwitch"},
                 {"type": RANGE, "instance": "brightness"},
                 {"type": COLOR, "instance": "colorRgb"},
                 {"type": SEGMENT, "instance": "segmentedColorRgb",
                  "parameters": {"fields": [{"fieldName": "segment",
                                             "elementRange": {"min": 0, "max": 4}}]}},
                 {"type": SCENE, "instance": "snapshot",
                  "parameters": {"options": [{"name": "Relax", "value": 71}]}}
             ]}
        ], 0, 200)
        self.board = Board(self.client, Path(directory.name) / "lights.json")
        self.addCleanup(self.board.workers.shutdown)
        self.board.save({"abc": {"name": "Rope", "sku": "H61D5"}}, {})

    def command(self, instance, value):
        return self.board.request("device-control", {"id": "abc", "instance": instance, "value": value})

    def test_profile_exposes_device_specific_segments(self):
        detail = self.board.request("device-detail", {"id": "abc"})
        self.assertEqual(detail["segments"], [0, 1, 2, 3, 4])
        self.assertIn("colorRgb", detail["capabilities"])
        self.assertNotIn("segmentedBrightness", detail["capabilities"])

    def test_power_color_and_brightness(self):
        self.command("powerSwitch", True)
        self.command("brightness", 55)
        self.command("colorRgb", 0xFF0080)
        calls = [call.args for call in self.client.control.call_args_list]
        self.assertEqual([call[-1] for call in calls], [1, 55, 0xFF0080])
        self.assertEqual(calls[2][2:4], (COLOR, "colorRgb"))

    def test_segment_zero_and_color(self):
        self.command("segmentedColorRgb", {"segment": [0, 0, 2], "rgb": 0x1188FF})
        self.assertEqual(self.client.control.call_args.args[-1],
                         {"segment": [0, 2], "rgb": 0x1188FF})

    def test_invalid_values_never_reach_govee(self):
        cases = [
            ("powerSwitch", 1), ("brightness", 101), ("brightness", True),
            ("colorRgb", -1), ("colorRgb", 0x1000000),
            ("segmentedColorRgb", {"segment": [5], "rgb": 0}),
            ("segmentedColorRgb", {"segment": [], "rgb": 0}),
            ("segmentedBrightness", {"segment": [0], "brightness": 50}),
            ("snapshot", 999), ("invalid", 1),
        ]
        for instance, value in cases:
            with self.subTest(instance=instance, value=value):
                with self.assertRaises(ValueError):
                    self.command(instance, value)
        self.client.control.assert_not_called()

    def test_snapshot_value_must_be_announced(self):
        self.command("snapshot", 71)
        self.assertEqual(self.client.control.call_args.args[2:],
                         (SCENE, "snapshot", 71))

    def test_unknown_device(self):
        with self.assertRaises(ValueError):
            self.board.request("device-detail", {"id": "missing"})

    def test_profile_cache(self):
        self.board.request("device-detail", {"id": "abc"})
        self.command("brightness", 30)
        self.command("brightness", 60)
        self.assertEqual(self.client.get_devices.call_count, 1)


if __name__ == "__main__":
    unittest.main()
