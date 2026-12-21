"""Configurable musical roles, API-independent effects, and simulation output."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path

from .music import MusicalEvent


@dataclass(slots=True)
class LightProfile:
    name: str
    role: str
    segments: int = 15
    effect: str = "flash"
    settings: dict = field(default_factory=dict)


def load_profiles(path: str | None = None) -> list[LightProfile]:
    if path is None:
        return [LightProfile("Light A", "percussion", 15, "flash"),
                LightProfile("Light B", "melodic", 15, "segment_chase")]
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    profiles = [LightProfile(**item) for item in data.get("lights", [])]
    if not profiles:
        raise ValueError("role configuration must include a non-empty 'lights' array")
    return profiles


def role_value(event: MusicalEvent, role: str) -> float:
    role = role.casefold()
    if role in ("percussion", "transient", "onset"):
        return max(float(event.onset), event.transient if event.onset else 0.0)
    if role == "bass":
        return event.bass
    if role in ("melodic", "mids"):
        return event.mids
    if role in ("highfrequency", "highs"):
        return event.highs
    if role == "ambient":
        return event.energy
    if role == "beat":
        return float(event.beat)
    raise ValueError(f"unknown musical role: {role}")


@dataclass(slots=True)
class VisualState:
    brightness: int = 15
    color: tuple[int, int, int] = (40, 80, 255)
    segments: list[tuple[int, int, int]] = field(default_factory=list)


class Effect:
    def __init__(self, profile: LightProfile):
        self.profile = profile
        self.state = VisualState(segments=[(40, 80, 255)] * profile.segments)

    def update(self, event: MusicalEvent) -> VisualState:
        value = role_value(event, self.profile.role)
        self._update(event, value)
        return replace(self.state, segments=self.state.segments.copy())

    def _update(self, event: MusicalEvent, value: float) -> None:
        raise NotImplementedError


class FlashEffect(Effect):
    def _update(self, event: MusicalEvent, value: float) -> None:
        peak = int(self.profile.settings.get("peak", 100))
        decay = float(self.profile.settings.get("decay", 0.72))
        self.state.brightness = min(peak, int(self.state.brightness * decay))
        if event.beat or (event.onset and value >= float(self.profile.settings.get("threshold", 0.2))):
            self.state.brightness = peak


class PulseEffect(Effect):
    def _update(self, event: MusicalEvent, value: float) -> None:
        base = int(self.profile.settings.get("base", 15))
        amplitude = int(self.profile.settings.get("amplitude", 70))
        phase = 2 * math.pi * event.timestamp * (event.bpm or 120) / 60
        self.state.brightness = max(0, min(100, base + int(amplitude * (0.5 + 0.5 * math.sin(phase)) * min(1, value * 4 + 0.25))))


class SegmentChaseEffect(Effect):
    def __init__(self, profile: LightProfile):
        super().__init__(profile)
        self.position = -1

    def _update(self, event: MusicalEvent, value: float) -> None:
        colors = [(8, 10, 28)] * self.profile.segments
        if event.beat or event.onset:
            self.position = (self.position + 1) % self.profile.segments
        if self.position >= 0 and self.profile.segments:
            colors[self.position] = tuple(self.profile.settings.get("accent", [0, 180, 255]))
        self.state.segments = colors
        self.state.brightness = max(10, min(100, 20 + int(value * 80)))


class SmoothTransitionEffect(Effect):
    def _update(self, event: MusicalEvent, value: float) -> None:
        raise NotImplementedError("smooth transition is planned after the first offline block")


class ColorWaveEffect(Effect):
    def _update(self, event: MusicalEvent, value: float) -> None:
        raise NotImplementedError("color wave is planned after the first offline block")


EFFECTS = {"flash": FlashEffect, "pulse": PulseEffect, "segment_chase": SegmentChaseEffect,
           "color_wave": ColorWaveEffect, "smooth_transition": SmoothTransitionEffect}


class EffectsEngine:
    def __init__(self, profiles: list[LightProfile]):
        self.effects = {}
        for profile in profiles:
            try:
                effect_type = EFFECTS[profile.effect]
            except KeyError as exc:
                raise ValueError(f"unknown effect: {profile.effect}") from exc
            self.effects[profile.name] = effect_type(profile)

    def render(self, event: MusicalEvent) -> dict[str, VisualState]:
        return {name: effect.update(event) for name, effect in self.effects.items()}


class SimulationOutput:
    def __init__(self, verbose: bool = True):
        self.verbose = verbose
        self.events = 0
        self.last_states: dict[str, VisualState] = {}

    def consume(self, event: MusicalEvent, states: dict[str, VisualState]) -> None:
        self.events += 1
        self.last_states = states
        if not self.verbose:
            return
        print(f"t={event.timestamp:7.2f}s RMS={event.energy:.3f} bands={event.bass:.3f}/{event.mids:.3f}/{event.highs:.3f} onset={int(event.onset)} beat={int(event.beat)} BPM={event.bpm or 0:5.1f} conf={event.confidence:.2f}")
        for name, state in states.items():
            lit = "".join("■" if max(rgb) > 100 else "·" for rgb in state.segments)
            print(f"  {name:12} brightness={state.brightness:3} {lit}")
