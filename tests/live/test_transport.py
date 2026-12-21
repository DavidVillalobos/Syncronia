import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from light_engine.beat import Transport
from light_engine.launchpad import Board


class TransportTests(unittest.TestCase):
    def setUp(self):
        timer = patch("light_engine.beat.time.monotonic", return_value=0.)
        self.time = timer.start()
        self.addCleanup(timer.stop)
        self.clock = Transport()
        self.send = Mock(return_value=["OK"])

    def queue(self, grid=4):
        return self.clock.request("queue", dict(grid=grid, index=2), self.send)

    def test_next_boundary_once(self):
        for grid in (1, 4, 16, 32):
            with self.subTest(grid=grid):
                self.assertEqual(self.queue(grid)["pending"], (grid, 2))
                self.assertIsNone(self.clock.tick(grid / 2 - .001, None))
                self.clock.deliver(self.clock.tick(grid / 2, None))
                self.assertIsNone(self.clock.tick(grid / 2 + .001, None))
                self.send.assert_called_once()
                self.send.reset_mock()

    def test_manual_preserves_phase_until_reset(self):
        self.time.return_value = .75
        self.clock.request("tempo", dict(bpm=90))
        self.assertEqual(self.clock.beat(1.75), 3)
        self.clock.request("tempo", dict(bpm=90, reset=True))
        self.assertEqual(self.clock.beat(.75), 0)

    def test_link_follows_peer_and_cancels_on_disconnect(self):
        self.clock.tick(0, (1, 7.5, 128))
        self.assertEqual(self.queue()["pending"], (8, 2))
        self.assertEqual(self.clock.bpm, 128)
        self.assertIsNone(self.clock.tick(.24, (0, 8, 128)))
        self.assertIsNone(self.clock.pending)
        self.assertFalse(self.clock.linked)

    def test_override_and_rejoin(self):
        self.clock.request("tempo", dict(bpm=90))
        self.clock.tick(0, (1, 2, 128))
        self.assertEqual(self.clock.bpm, 90)
        self.clock.request("auto", {})
        self.clock.tick(0, (1, 2, 128))
        self.assertTrue(self.clock.linked)
        self.assertEqual(self.clock.bpm, 128)

    def test_replace_cancel_and_expiry(self):
        self.queue()
        self.queue(16)
        self.assertIsNone(self.clock.tick(2, None))
        self.clock.request("cancel", {})
        self.assertIsNone(self.clock.tick(8, None))
        self.queue()
        self.assertIsNone(self.clock.tick(3, None))
        self.assertIsNone(self.clock.pending)

    def test_invalid_controls(self):
        for bpm in (0, 301, float("nan")):
            with self.assertRaises(ValueError):
                self.clock.request("tempo", dict(bpm=bpm))
        with self.assertRaises(ValueError):
            self.queue(0)

    def test_selection_and_scene_frozen_before_dispatch(self):
        with TemporaryDirectory() as directory:
            client = Mock()
            board = Board(client, Path(directory) / "board.json")
            with board.workers:
                lights = {"a": dict(name="Sala", sku="H")}
                board.save(lights, {"2": dict(effect=dict(name="Build", value=0))})
                body = dict(index=2, ids=["a", "a"], grid=4)
                self.clock.request("queue", body, board.request("queue", body))
                body["ids"].clear()
                board.save(lights, {})
                client.control.assert_not_called()
                self.clock.deliver(self.clock.tick(2, None))
                client.control.assert_called_once_with(
                    "H", "a", "devices.capabilities.dynamic_scene", "diyScene", 0)
