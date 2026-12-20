import math
import unittest

from light_engine.audio import AudioBlock, SyntheticAudioSource
from light_engine.lighting import EffectsEngine, LightProfile, load_profiles, role_value
from light_engine.music import MusicAnalyzer, MusicalEvent
from light_engine.reactive import run_simulation


class AnalyzerTests(unittest.TestCase):
    def test_energy_bands_distinguish_low_and_high_tones(self):
        analyzer = MusicAnalyzer()
        rate, size = 22050, 1024
        bass = AudioBlock([0.5 * math.sin(2 * math.pi * 80 * i / rate) for i in range(size)], rate, 0)
        highs = AudioBlock([0.5 * math.sin(2 * math.pi * 6000 * i / rate) for i in range(size)], rate, 1)
        low_event = analyzer.analyze(bass)
        high_event = analyzer.analyze(highs)
        self.assertGreater(low_event.bass, low_event.highs)
        self.assertGreater(high_event.highs, high_event.bass)
        self.assertGreater(low_event.energy, 0.1)

    def test_synthetic_source_emits_mono_blocks(self):
        block = SyntheticAudioSource().read()
        self.assertEqual(len(block.samples), 1024)
        self.assertTrue(all(-1 <= value <= 1 for value in block.samples))


class EffectsTests(unittest.TestCase):
    def setUp(self):
        self.profiles = [LightProfile("A", "percussion", 8, "flash"),
                         LightProfile("B", "bass", 6, "segment_chase")]
        self.engine = EffectsEngine(self.profiles)

    def event(self, **changes):
        values = dict(timestamp=1, energy=0.4, bass=0.1, mids=0.2, highs=0.1,
                      onset=False, transient=0, beat=False, bpm=120, confidence=0.8)
        values.update(changes)
        return MusicalEvent(**values)

    def test_flash_reacts_to_beat(self):
        state = self.engine.render(self.event(beat=True))["A"]
        self.assertEqual(state.brightness, 100)

    def test_segment_chase_moves_only_its_light(self):
        first = self.engine.render(self.event(onset=True, bass=0.4))
        self.assertEqual(max(max(c) for c in first["B"].segments), 255)
        second = self.engine.render(self.event(timestamp=2, onset=True, bass=0.4))
        self.assertNotEqual(first["B"].segments, second["B"].segments)
        self.assertEqual(len(second["A"].segments), 8)

    def test_roles_are_configurable_and_measurable(self):
        event = self.event(bass=0.7, mids=0.3)
        self.assertEqual(role_value(event, "bass"), 0.7)
        self.assertEqual(load_profiles("roles.example.json")[1].role, "melodic")

    def test_offline_runtime_runs_two_lights(self):
        result = run_simulation(SyntheticAudioSource(), self.profiles, duration=0.02,
                                verbose=False, realtime=False)
        self.assertGreater(result.events, 0)
        self.assertEqual(set(result.last_states), {"A", "B"})


if __name__ == "__main__":
    unittest.main()
