"""Audio sources used by the offline reactive-lighting pipeline."""
from __future__ import annotations

import math
import struct
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(slots=True)
class AudioBlock:
    samples: list[float]
    sample_rate: int
    timestamp: float


class AudioSource(Protocol):
    sample_rate: int
    block_size: int

    def read(self) -> AudioBlock | None: ...
    def close(self) -> None: ...


class SyntheticAudioSource:
    """Generate a deterministic 120 BPM kick, hats, and a changing tone."""

    def __init__(self, sample_rate: int = 22050, block_size: int = 1024):
        self.sample_rate = sample_rate
        self.block_size = block_size
        self._sample = 0

    def read(self) -> AudioBlock:
        start = self._sample
        samples: list[float] = []
        for offset in range(self.block_size):
            n = start + offset
            t = n / self.sample_rate
            beat_phase = t % 0.5
            kick = math.sin(2 * math.pi * (55 - 28 * min(beat_phase / 0.12, 1)) * t)
            kick *= math.exp(-beat_phase * 28) if beat_phase < 0.22 else 0.0
            hat_phase = t % 0.25
            hat = math.sin(2 * math.pi * 6200 * t) * (math.exp(-hat_phase * 90) if hat_phase < 0.06 else 0)
            melody = 0.18 * math.sin(2 * math.pi * (440 if int(t / 2) % 2 == 0 else 523.25) * t)
            samples.append(max(-1.0, min(1.0, 0.8 * kick + 0.18 * hat + melody)))
        self._sample += self.block_size
        return AudioBlock(samples, self.sample_rate, start / self.sample_rate)

    def close(self) -> None:
        pass


class WavAudioSource:
    """Read PCM WAV audio and downmix channels to mono float samples."""

    def __init__(self, path: str | Path, block_size: int = 1024):
        self._wave = wave.open(str(path), "rb")
        self.channels = self._wave.getnchannels()
        self.sample_rate = self._wave.getframerate()
        self.block_size = block_size
        self.width = self._wave.getsampwidth()
        if self.width not in (1, 2, 3, 4):
            self._wave.close()
            raise ValueError("WAV must use 8, 16, 24, or 32-bit PCM")
        self._sample = 0

    def read(self) -> AudioBlock | None:
        raw = self._wave.readframes(self.block_size)
        if not raw:
            return None
        values = _decode_pcm(raw, self.width)
        mono = [sum(values[i:i + self.channels]) / self.channels
                for i in range(0, len(values), self.channels)]
        timestamp = self._sample / self.sample_rate
        self._sample += len(mono)
        return AudioBlock(mono, self.sample_rate, timestamp)

    def close(self) -> None:
        self._wave.close()


def _decode_pcm(data: bytes, width: int) -> list[float]:
    if width == 1:
        return [(v - 128) / 128.0 for v in data]
    if width == 2:
        count = len(data) // 2
        return [v / 32768.0 for v in struct.unpack("<" + "h" * count, data[:count * 2])]
    if width == 3:
        result = []
        for i in range(0, len(data) - 2, 3):
            value = data[i] | (data[i + 1] << 8) | (data[i + 2] << 16)
            if value & 0x800000:
                value -= 1 << 24
            result.append(value / 8388608.0)
        return result
    count = len(data) // 4
    return [v / 2147483648.0 for v in struct.unpack("<" + "i" * count, data[:count * 4])]


class CoreAudioSource:
    """Optional sounddevice capture; device_name can be a name substring or index."""

    def __init__(self, device_name: str | None = None, sample_rate: int = 22050,
                 block_size: int = 1024):
        try:
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError("Device capture requires sounddevice; install requirements-audio.txt") from exc
        self.sample_rate = sample_rate
        self.block_size = block_size
        self._sd = sd
        self._queue = __import__("queue").Queue(maxsize=8)
        device = _resolve_input_device(sd, device_name)
        self._stream = sd.InputStream(
            samplerate=sample_rate, blocksize=block_size, device=device,
            channels=1, dtype="float32", callback=self._callback,
        )
        self._stream.start()
        self._sample = 0

    def _callback(self, indata, frames, time_info, status):
        data = [float(row[0]) for row in indata]
        try:
            self._queue.put_nowait(data)
        except __import__("queue").Full:
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(data)
            except Exception:
                pass

    def read(self) -> AudioBlock:
        data = self._queue.get()
        timestamp = self._sample / self.sample_rate
        self._sample += len(data)
        return AudioBlock(data, self.sample_rate, timestamp)

    def close(self) -> None:
        self._stream.stop()
        self._stream.close()


def _resolve_input_device(sd, requested: str | None):
    if requested is None:
        return None
    try:
        return int(requested)
    except ValueError:
        query = requested.casefold()
        matches = [i for i, device in enumerate(sd.query_devices())
                   if device["max_input_channels"] > 0 and query in device["name"].casefold()]
        if len(matches) != 1:
            raise ValueError(f"Audio device {requested!r} matched {len(matches)} inputs; list devices and use an exact name or index")
        return matches[0]


def list_audio_inputs() -> list[tuple[int, str, int]]:
    try:
        import sounddevice as sd
    except ImportError as exc:
        raise RuntimeError("Listing audio devices requires sounddevice; install requirements-audio.txt") from exc
    return [(i, d["name"], d["max_input_channels"])
            for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] > 0]
