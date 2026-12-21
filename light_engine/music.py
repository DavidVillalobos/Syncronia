"""Local, dependency-free feature extraction and musical event bus."""
from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

from .audio import AudioBlock


@dataclass(slots=True)
class MusicalEvent:
    timestamp: float
    energy: float
    bass: float
    mids: float
    highs: float
    onset: bool
    transient: float
    beat: bool
    bpm: float | None
    confidence: float


class MusicalEventBus:
    """Synchronous fan-out; subscribers should do bounded work per event."""

    def __init__(self):
        self._subscribers: list[Callable[[MusicalEvent], None]] = []

    def subscribe(self, callback: Callable[[MusicalEvent], None]) -> None:
        self._subscribers.append(callback)

    def publish(self, event: MusicalEvent) -> None:
        for callback in tuple(self._subscribers):
            callback(event)


def _fft(values: list[complex]) -> list[complex]:
    n = len(values)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            values[i], values[j] = values[j], values[i]
    length = 2
    while length <= n:
        angle = -2 * math.pi / length
        root = complex(math.cos(angle), math.sin(angle))
        for start in range(0, n, length):
            factor = 1 + 0j
            half = length // 2
            for k in range(start, start + half):
                even = values[k]
                odd = values[k + half] * factor
                values[k] = even + odd
                values[k + half] = even - odd
                factor *= root
        length *= 2
    return values


class MusicAnalyzer:
    def __init__(self, smoothing: float = 0.35, onset_sensitivity: float = 1.65):
        self.smoothing = smoothing
        self.onset_sensitivity = onset_sensitivity
        self._previous_spectrum: list[float] | None = None
        self._flux_history: deque[float] = deque(maxlen=24)
        self._rms_smooth = 0.0
        self._bands = [0.0, 0.0, 0.0]
        self._onsets: deque[float] = deque(maxlen=24)
        self._last_beat: float | None = None
        self._bpm: float | None = None
        self._last_time: float | None = None

    def analyze(self, block: AudioBlock) -> MusicalEvent:
        samples = block.samples
        if not samples:
            return MusicalEvent(block.timestamp, 0, 0, 0, 0, False, 0, False, self._bpm, 0)
        n = len(samples)
        rms = math.sqrt(sum(x * x for x in samples) / n)
        self._rms_smooth = self._smooth(self._rms_smooth, rms)
        fft_size = 1 << (n.bit_length() - 1)
        frame = samples[-fft_size:]
        spectrum_complex = _fft([complex(frame[i] * (0.5 - 0.5 * math.cos(2 * math.pi * i / max(1, fft_size - 1))), 0)
                                 for i in range(fft_size)])
        mags = [abs(v) / fft_size for v in spectrum_complex[:fft_size // 2 + 1]]
        freqs = [i * block.sample_rate / fft_size for i in range(len(mags))]
        power = [v * v for v in mags]
        bounds = ((20, 250), (250, 4000), (4000, block.sample_rate / 2 + 1))
        current_bands = []
        for low, high in bounds:
            selected = [p for f, p in zip(freqs, power) if low <= f < high]
            # Integrate power across the band. Averaging per bin penalizes
            # wider bands even for tones with identical amplitude.
            current_bands.append(math.sqrt(sum(selected)))
        self._bands = [self._smooth(old, new) for old, new in zip(self._bands, current_bands)]

        flux = 0.0
        if self._previous_spectrum is not None:
            flux = sum(max(0.0, now - prev) for now, prev in zip(mags, self._previous_spectrum))
        self._previous_spectrum = mags
        average_flux = sum(self._flux_history) / max(1, len(self._flux_history))
        threshold = max(0.0008, average_flux * self.onset_sensitivity)
        onset = len(self._flux_history) >= 3 and flux > threshold
        self._flux_history.append(flux)

        transient = min(1.0, flux / max(threshold * 3, 1e-6)) if onset else 0.0
        now = block.timestamp + n / block.sample_rate
        if onset:
            self._onsets.append(now)
        bpm, confidence = self._estimate_tempo()
        beat = False
        if onset and bpm is not None:
            interval = 60.0 / bpm
            if self._last_beat is None or now - self._last_beat >= interval * 0.72:
                beat = True
                self._last_beat = now
        self._last_time = now
        return MusicalEvent(
            timestamp=now, energy=self._rms_smooth,
            bass=self._bands[0], mids=self._bands[1], highs=self._bands[2],
            onset=onset, transient=transient, beat=beat, bpm=self._bpm,
            confidence=confidence,
        )

    def _smooth(self, old: float, new: float) -> float:
        return old + self.smoothing * (new - old)

    def _estimate_tempo(self) -> tuple[float | None, float]:
        if len(self._onsets) < 4:
            return self._bpm, 0.0
        intervals = [b - a for a, b in zip(self._onsets, list(self._onsets)[1:])]
        candidates = [x for x in intervals if 0.25 <= x <= 1.0]
        if not candidates:
            return self._bpm, 0.0
        median = sorted(candidates)[len(candidates) // 2]
        target = 60.0 / median
        if self._bpm is not None:
            # Avoid half/double tempo jumps when a subdivision is detected.
            alternatives = [target, target * 2, target / 2]
            target = min((x for x in alternatives if 60 <= x <= 200), key=lambda x: abs(x - self._bpm), default=target)
            target = self._smooth(self._bpm, target)
        self._bpm = max(60.0, min(200.0, target))
        regularity = 1.0 - min(1.0, (max(candidates) - min(candidates)) / max(median, 1e-6))
        return self._bpm, max(0.0, min(1.0, 0.25 + 0.75 * regularity))
