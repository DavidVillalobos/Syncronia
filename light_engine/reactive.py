"""Offline runner shared by the reactive CLI and simulation tests."""
import time

from .audio import AudioSource
from .lighting import EffectsEngine, LightProfile, SimulationOutput
from .music import MusicAnalyzer, MusicalEventBus


def run_simulation(source: AudioSource, profiles: list[LightProfile], duration=8.,
                   verbose=True, realtime=True) -> SimulationOutput:
    try:
        analyzer = MusicAnalyzer()
        engine = EffectsEngine(profiles)
        output = SimulationOutput(verbose)
        bus = MusicalEventBus()
        bus.subscribe(lambda event: output.consume(event, engine.render(event)))
        start = time.monotonic()
        while not realtime or time.monotonic() - start < duration:
            block = source.read()
            if block is None or block.timestamp >= duration:
                break
            if realtime:
                time.sleep(max(0, start + block.timestamp - time.monotonic()))
            bus.publish(analyzer.analyze(block))
        return output
    finally:
        source.close()
