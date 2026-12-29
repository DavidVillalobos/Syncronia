"""Light Studio tests with fake Govee responses; no hardware required."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from light_engine.launchpad import Board

MUSIC = "devices.capabilities.music_setting"
DIY = "devices.capabilities.diy_color_setting"
COLOR = "devices.capabilities.color_setting"

class StudioTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "board.json"
        self.client = Mock()
        self.client.get_devices.return_value = ([
            {"device": key, "sku": "H", "capabilities": [
                {"instance": "colorRgb", "type": COLOR},
                {"instance": "musicMode", "type": MUSIC, "parameters": {
                    "fields": [
                        {"fieldName": "musicMode", "dataType": "ENUM", "required": True,
                         "options": [{"name": "Calm", "value": i}]},
                        {"fieldName": "sensitivity", "dataType": "INTEGER", "required": True,
                         "range": {"min": 0, "max": 100}},
                        {"fieldName": "autoColor", "dataType": "ENUM",
                         "options": [{"name": "off", "value": 0}, {"name": "on", "value": 1}]},
                        {"fieldName": "rgb", "dataType": "INTEGER",
                         "range": {"min": 0, "max": 16777215}},
                    ]}}
            ]} for i, key in enumerate(("a", "b"))], 0, 200)
        self.client.get_scenes.return_value = ({}, 0, 200)
        self.client.get_diy_scenes.return_value = ({"capabilities": [
            {"type": DIY, "instance": "diyScene", "parameters": {
                "options": [{"name": "Fade", "value": 0}]}}]}, 0, 200)
        self.board = Board(self.client, self.path)
        self.addCleanup(self.board.workers.shutdown)
        self.board.request("sync", {})

    def zone(self, name, key, instance, value):
        return self.board.request("zone-save", {"zone": name, "id": key,
            "commands": [{"instance": instance, "value": value}]})

    def test_native_music_zero_and_diy_type(self):
        detail = self.board.device_detail("a")
        self.assertTrue(detail["music"])
        self.board.device_control({"id": "a", "instance": "musicMode",
                                   "value": {"musicMode": 0, "sensitivity": 80}})
        self.board.device_control({"id": "a", "instance": "diyScene", "value": 0})
        self.assertEqual(self.client.control.call_args_list[0].args[2], MUSIC)
        self.assertEqual(self.client.control.call_args.args[2:], (DIY, "diyScene", 0))

    def test_music_invalid_not_sent(self):
        for value in ({"musicMode": 1, "sensitivity": 50}, {"musicMode": 0},
                      {"musicMode": 0, "sensitivity": 101}, {"musicMode": False, "sensitivity": 50},
                      {"musicMode": 0, "sensitivity": 60, "unknown": 1}):
            with self.assertRaises(ValueError):
                self.board.device_control({"id": "a", "instance": "musicMode", "value": value})
        self.client.control.assert_not_called()

    def test_zones_persist_and_apply_different_behaviors(self):
        self.zone("Ambiental", "a", "colorRgb", 0x8844AA)
        self.zone("Dinámica", "b", "musicMode", {"musicMode": 1, "sensitivity": 65})
        self.client.control.assert_not_called()
        self.board.request("sync", {})
        restarted = Board(self.client, self.path)
        self.addCleanup(restarted.workers.shutdown)
        results = restarted.request("zone-apply", {})
        self.assertTrue(all(r["ok"] for r in results.values()))
        self.assertCountEqual([c.args for c in self.client.control.call_args_list],
                              [("H", "a", COLOR, "colorRgb", 0x8844AA),
                               ("H", "b", MUSIC, "musicMode", {"musicMode": 1, "sensitivity": 65})])

    def test_move_and_remove_zone(self):
        self.zone("Ambiental", "a", "colorRgb", 1)
        self.zone("Decorativa", "a", "colorRgb", 2)
        self.assertNotIn("Ambiental", self.board.state["zones"])
        self.board.request("zone-remove", {"zone": "Decorativa", "id": "a"})
        self.assertEqual(self.board.state["zones"], {})

    def test_partial_failure(self):
        self.zone("Ambiental", "a", "colorRgb", 1)
        self.zone("Ambiental", "b", "colorRgb", 2)
        def control(sku, key, *args):
            if key == "a":
                raise ValueError("offline")
        self.client.control.side_effect = control
        result = self.board.request("zone-apply", {"zone": "Ambiental"})
        self.assertFalse(result["a"]["ok"])
        self.assertTrue(result["b"]["ok"])

    def test_device_id_change_removes_stale_config(self):
        self.zone("Ambiental", "a", "colorRgb", 1)
        self.board.request("device", {"old": "a", "id": "new", "sku": "H", "name": "New"})
        self.assertEqual(self.board.state["zones"], {})

if __name__ == "__main__":
    unittest.main()
