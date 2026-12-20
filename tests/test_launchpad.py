import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import Mock

from light_engine.launchpad import Board


class LaunchpadTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.client = Mock()
        self.path = Path(directory.name) / "pads.json"
        self.board = Board(self.client, self.path)
        self.addCleanup(self.board.workers.shutdown)
        self.client.get_devices.return_value = ([dict(device=k, sku="H", deviceName=k)
                                                 for k in "abc"], 0, 200)
        self.board.request("sync", {})
        self.options = [{"name": "Fade", "value": value} for value in (0, {"id": 22})]
        self.client.get_diy_scenes.side_effect = lambda sku, key: (
            {"capabilities": [{"instance": "diyScene", "parameters": {
                "options": self.options if key != "c" else []}}]}, 0, 200)
        self.board.request("catalog", {})
        self.board.request("assign", dict(index=15, label="Drop", effect=self.options[1]))

    def test_snapshot_ids_are_local(self):
        def device(key, values):
            options = [dict(name="Warm Light", value=v) for v in values]
            return dict(device=key, sku="H", capabilities=[
                dict(instance="snapshot", parameters=dict(options=options))])

        self.client.get_devices.return_value = (
            [device("a", [11]), device("b", [22]), device("c", [33, 44])], 0, 200)
        self.board.request("snapshots", {})
        effect = dict(instance="snapshot", name="Warm Light")
        self.board.request("assign", dict(index=0, label="Warm", effect=effect))
        board = Board(self.client, self.path)
        self.addCleanup(board.workers.shutdown)
        results = board.request("play", dict(index=0, ids=["a", "b", "c"]))
        self.assertIn("duplicado", results[2])
        self.assertCountEqual([(c.args[1], *c.args[3:]) for c in self.client.control.call_args_list],
                              [("a", "snapshot", 11), ("b", "snapshot", 22)])
        self.client.control.reset_mock()
        self.client.get_devices.return_value = ([device("b", [22])], 0, 200)
        board.request("snapshots", {})
        self.assertIn("no disponible", board.request("play", dict(index=0, ids=["a"]))[0])
        self.client.control.assert_not_called()

    def test_catalog_refresh(self):
        self.assertEqual(self.board.request("catalog", {})["b"]["options"], self.options)
        self.assertEqual(self.client.get_diy_scenes.call_count, 3)
        self.client.get_diy_scenes.side_effect = ValueError("offline")
        result = self.board.request("catalog", {"refresh": True})
        self.assertEqual(result["a"], dict(options=self.options, error="offline"))
        self.assertEqual(self.client.get_diy_scenes.call_count, 6)

    def test_restart_and_selection(self):
        board = Board(self.client, self.path)
        self.addCleanup(board.workers.shutdown)
        board.request("play", dict(index=15, ids=["b", "c", "b"]))
        calls = [call.args for call in self.client.control.call_args_list]
        self.assertCountEqual(calls, [
            ("H", k, "devices.capabilities.dynamic_scene", "diyScene", {"id": 22})
            for k in "bc"])
        self.client.control.reset_mock()
        board.request("play", dict(index=15, ids=["a"]))
        self.assertEqual(self.client.control.call_args.args[1], "a")
        with self.assertRaises(ValueError):
            board.request("play", dict(index=15, ids=[]))

    def test_parallel_dispatch(self):
        ready = Barrier(3, timeout=2)
        self.client.control.side_effect = lambda *args: ready.wait()
        results = self.board.request("play", dict(index=15, ids=["c", "a", "b"]))
        self.assertEqual(results, [f"{key}: ✓ Fade" for key in "cab"])

    def test_partial_failure(self):
        def control(sku, key, *args):
            if key == "a":
                raise ValueError("offline")

        self.client.control.side_effect = control
        results = self.board.request("play", dict(index=15, ids=["a", "b"]))
        self.assertIn("offline", results[0])
        self.assertIn("✓", results[1])

    def test_edit(self):
        self.board.request("device", dict(old="b", id="new", sku="H", name="Barra"))
        self.assertEqual(self.board.state["pads"]["15"]["effect"], self.options[1])

    def test_migration(self):
        legacy = {"label": "Drop", "effects": {"a": self.options[0]}}
        self.board.save(self.board.state["lights"], {"15": legacy})
        board = Board(self.client, self.path)
        self.addCleanup(board.workers.shutdown)
        self.assertEqual(board.state["pads"]["15"], dict(label="Drop", effect=self.options[0]))
        board.request("play", dict(index=15, ids=["c"]))
        self.assertEqual(self.client.control.call_args.args[-1], 0)
