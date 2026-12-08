"""Streaming audio ring-buffer and sliding-window generator."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import librosa
import numpy as np

from hushguard_ai.config import AudioConfig


@dataclass(slots=True)
class StreamWindow:
    """A single fixed-length sliding audio window produced by AudioStreamProcessor."""

    window_index: int
    waveform: np.ndarray
    sample_rate: int
    start_offset_seconds: float
    end_offset_seconds: float
    timestamp: datetime


class AudioStreamProcessor:
    """Buffers incoming PCM chunks of arbitrary length and emits overlapping analysis windows."""

    def __init__(
        self,
        config: AudioConfig | None = None,
        start_time: datetime | None = None,
    ) -> None:
        self.config = config or AudioConfig()
        self.sample_rate = self.config.sample_rate
        self.window_samples = self.config.window_samples
        self.hop_samples = self.config.hop_samples
        self.start_time = start_time or datetime.now(timezone.utc)
        self._buffer: deque[float] = deque()
        self._total_samples_consumed: int = 0
        self._next_emit_sample: int = self.window_samples
        self._window_index: int = 0

    def reset(self, start_time: datetime | None = None) -> None:
        self._buffer.clear()
        self._total_samples_consumed = 0
        self._next_emit_sample = self.window_samples
        self._window_index = 0
        self.start_time = start_time or datetime.now(timezone.utc)

    @property
    def total_duration_seconds(self) -> float:
        """Total accepted mono audio duration for this stream session."""
        return self._total_samples_consumed / self.sample_rate

    def push_chunk(
        self,
        chunk: np.ndarray,
        sample_rate: int | None = None,
    ) -> list[StreamWindow]:
        """Ingest a PCM audio chunk and return all newly completed sliding windows."""
        arr = np.asarray(chunk, dtype=np.float32)
        if arr.ndim > 1:
            arr = np.mean(arr, axis=-1, dtype=np.float32)
        arr = np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=-1.0)

        sr = sample_rate or self.sample_rate
        if sr < 8000 or sr > 96000:
            raise ValueError("Sample rate must be between 8 kHz and 96 kHz.")
        if len(arr) / sr > 5.0:
            raise ValueError("A stream chunk cannot exceed five seconds.")
        if sr != self.sample_rate and len(arr) > 0:
            arr = librosa.resample(arr, orig_sr=sr, target_sr=self.sample_rate).astype(
                np.float32
            )

        if len(arr) == 0:
            return []

        self._buffer.extend(arr.tolist())
        self._total_samples_consumed += len(arr)

        windows: list[StreamWindow] = []
        while len(self._buffer) >= self.window_samples:
            buf_arr = np.fromiter(
                (self._buffer[i] for i in range(self.window_samples)),
                dtype=np.float32,
                count=self.window_samples,
            )
            end_sample = self._next_emit_sample
            start_sample = end_sample - self.window_samples
            start_sec = start_sample / self.sample_rate
            end_sec = end_sample / self.sample_rate
            win_ts = self.start_time + timedelta(seconds=end_sec)

            windows.append(
                StreamWindow(
                    window_index=self._window_index,
                    waveform=buf_arr,
                    sample_rate=self.sample_rate,
                    start_offset_seconds=start_sec,
                    end_offset_seconds=end_sec,
                    timestamp=win_ts,
                )
            )
            self._window_index += 1
            self._next_emit_sample += self.hop_samples

            drop = min(self.hop_samples, len(self._buffer))
            for _ in range(drop):
                self._buffer.popleft()

        return windows

    def flush(self) -> list[StreamWindow]:
        """Pad and emit any remaining buffered audio >= 0.25s at end of stream."""
        min_tail = max(int(0.25 * self.sample_rate), 1)
        if len(self._buffer) < min_tail:
            self._buffer.clear()
            return []

        tail = np.array(list(self._buffer), dtype=np.float32)
        padded = np.zeros(self.window_samples, dtype=np.float32)
        take = min(len(tail), self.window_samples)
        padded[:take] = tail[:take]
        end_sec = self._total_samples_consumed / self.sample_rate
        start_sec = max(0.0, end_sec - (take / self.sample_rate))
        win = StreamWindow(
            window_index=self._window_index,
            waveform=padded,
            sample_rate=self.sample_rate,
            start_offset_seconds=start_sec,
            end_offset_seconds=end_sec,
            timestamp=self.start_time + timedelta(seconds=end_sec),
        )
        self._window_index += 1
        self._buffer.clear()
        return [win]
