# -*- coding: utf-8 -*-
"""
sound_fx.py — Bộ tổng hợp âm thanh Foley chiến thuật trong RAM (100% Python + NumPy).
Tạo hiệu ứng WAV mượt mà (cất cánh, vượt cổng đua, turbo boost, thả hàng, báo động, chiến thắng)
thay cho tiếng Beep đơn điệu mà không cần file âm thanh ngoài.
"""

import io
import logging
import threading
import wave
import numpy as np

_log = logging.getLogger(__name__)

try:
    import winsound
except ImportError:
    winsound = None

_SR = 22050


def _encode_wav(samples: np.ndarray) -> bytes:
    pcm = np.clip(samples, -0.95, 0.95)
    int16 = (pcm * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(_SR)
        wf.writeframes(int16.tobytes())
    return buf.getvalue()


def _tone(freq0: float, freq1: float, dur: float, amp: float = 0.28, wave_type: str = "kalimba") -> np.ndarray:
    n = max(1, int(_SR * dur))
    t = np.linspace(0.0, dur, n, endpoint=False)
    freqs = np.linspace(freq0, freq1, n)
    phase = 2.0 * np.pi * np.cumsum(freqs) / _SR
    if wave_type == "kalimba":
        sig = 0.72 * np.sin(phase) + 0.22 * np.sin(2.0 * phase) + 0.06 * np.sin(3.0 * phase)
    elif wave_type == "sine":
        sig = np.sin(phase)
    else:
        sig = np.tanh(1.6 * np.sin(phase))
    env = np.minimum(1.0, t / 0.010) * np.exp(-3.4 * (t / max(dur, 1e-4)))
    return sig * env * amp


def _seq_samples(notes) -> np.ndarray:
    parts = [_tone(f0, f1, d, a, wt) for f0, f1, d, a, wt in notes]
    return np.concatenate(parts)


def _noise(n: int, seed: float) -> np.ndarray:
    x = np.sin(np.arange(1, n + 1, dtype=np.float64) * 12.9898 + seed * 78.233) * 43758.5453
    return (x - np.floor(x)) * 2.0 - 1.0


def _build_raw_bank() -> dict[str, np.ndarray]:
    # Warm pentatonic Kalimba chimes + deterministic noise whooshes (zero numpy.random)
    t_b = np.linspace(0.0, 0.22, int(_SR * 0.22), endpoint=False)
    noise_b = _noise(t_b.size, 7.0)
    boost_sig = (np.convolve(noise_b, np.ones(12) / 12.0, mode="same") * 0.20 + _tone(262, 660, 0.22, 0.16, "kalimba")) * np.exp(-4.5 * t_b)

    t_c = np.linspace(0.0, 0.34, int(_SR * 0.34), endpoint=False)
    noise_c = _noise(t_c.size, 19.0)
    crash_sig = (np.convolve(noise_c, np.ones(28) / 28.0, mode="same") * 0.38 + _tone(140, 58, 0.34, 0.28, "tri")) * np.exp(-6.2 * t_c)

    t_v = np.linspace(0.0, 0.28, int(_SR * 0.28), endpoint=False)
    noise_v = _noise(t_v.size, 31.0)
    vortex_sig = (np.convolve(noise_v, np.ones(24) / 24.0, mode="same") * 0.24 + _tone(160, 110, 0.28, 0.16, "sine")) * np.exp(-3.8 * t_v)

    return {
        "TAKEOFF": _seq_samples([(392, 523, 0.11, 0.22, "kalimba"), (587, 784, 0.13, 0.24, "kalimba")]),
        "GATE_PASS": _seq_samples([(659, 659, 0.06, 0.22, "kalimba"), (988, 1046, 0.12, 0.24, "kalimba")]),
        "BOOST": boost_sig,
        "SCAN": _seq_samples([(880, 988, 0.08, 0.17, "kalimba")]),
        "BOUNCE": _seq_samples([(330, 523, 0.09, 0.22, "kalimba"), (523, 440, 0.09, 0.16, "kalimba")]),
        "CLICK": _seq_samples([(659, 784, 0.04, 0.14, "kalimba")]),
        "DROP_HIT": _seq_samples([(523, 523, 0.07, 0.22, "kalimba"), (784, 784, 0.14, 0.25, "kalimba")]),
        "TARGET_DONE": _seq_samples([(523, 523, 0.07, 0.22, "kalimba"), (659, 659, 0.07, 0.23, "kalimba"), (784, 784, 0.08, 0.24, "kalimba"), (1046, 1046, 0.16, 0.26, "kalimba")]),
        "BLOOM": _seq_samples([(523, 523, 0.06, 0.22, "kalimba"), (659, 659, 0.06, 0.22, "kalimba"), (784, 784, 0.07, 0.24, "kalimba"), (1046, 1046, 0.18, 0.26, "kalimba")]),
        "NFZ_WARN": _seq_samples([(440, 349, 0.09, 0.22, "tri"), (440, 349, 0.09, 0.22, "tri")]),
        "VORTEX": vortex_sig,
        "MOTOR_FAIL": _seq_samples([(310, 196, 0.15, 0.26, "tri"), (240, 148, 0.16, 0.24, "tri")]),
        "CRASH": crash_sig,
        "VICTORY": _seq_samples([(523, 523, 0.08, 0.22, "kalimba"), (659, 659, 0.08, 0.22, "kalimba"), (784, 784, 0.08, 0.24, "kalimba"), (1046, 1046, 0.10, 0.24, "kalimba"), (1318, 1318, 0.22, 0.26, "kalimba")]),
    }


class SoundFX:
    """Trình phát Foley âm thanh bất đồng bộ dùng PCM WAV tổng hợp sẵn có chỉnh âm lượng."""

    def __init__(self, volume_pct: int = 80):
        self.enabled = True
        self.volume = max(0.0, min(1.0, float(volume_pct) / 100.0))
        self._raw = _build_raw_bank() if winsound is not None else {}
        self._bank = {}
        self._rebuild_bank()

    def _rebuild_bank(self):
        if winsound is None:
            self._bank = {}
            return
        self._bank = {k: _encode_wav(sig * self.volume) for k, sig in self._raw.items()}

    def set_volume(self, volume_pct: int):
        new_vol = max(0.0, min(1.0, float(volume_pct) / 100.0))
        if abs(new_vol - self.volume) > 0.005:
            self.volume = new_vol
            self._rebuild_bank()

    def play(self, kind: str):
        if not self.enabled or self.volume <= 0.005 or winsound is None:
            return
        wav = self._bank.get(kind)
        if not wav:
            return

        try:
            winsound.PlaySound(wav, winsound.SND_MEMORY | winsound.SND_ASYNC)
        except Exception as err:
            _log.debug("SoundFX play failed: %s", err)


class RotorAudioEngine:
    """Continuous dynamic brushless motor hum using PyQt6.QtMultimedia (pure Python + NumPy).

    Safely degrades to silent no-op on offscreen / headless audio environments.
    """

    def __init__(self, sample_rate: int = 16000):
        self.sr = int(sample_rate)
        self.enabled = True
        self.volume = 0.25
        self._phase = 0.0
        self._sink = None
        self._io = None
        self._ready = False
        self._acc_dt = 0.0
        self._last_params = (0.0, 4, 0.0, False)

    def warm_up(self):
        """Initialize the audio sink once when idle so first takeoff never stalls the GUI thread."""
        if self.enabled and self.volume > 0.001 and not self._ready:
            self._ensure_sink()

    def _ensure_sink(self) -> bool:
        if self._ready:
            return self._sink is not None
        self._ready = True
        try:
            from PyQt6.QtCore import QCoreApplication
            if QCoreApplication.instance() is None:
                return False
            from PyQt6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
            dev = QMediaDevices.defaultAudioOutput()
            if dev.isNull():
                return False
            fmt = QAudioFormat()
            fmt.setSampleRate(self.sr)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            if not dev.isFormatSupported(fmt):
                return False
            self._sink = QAudioSink(dev, fmt)
            self._sink.setBufferSize(self.sr // 3)
            self._io = self._sink.start()
            return self._io is not None
        except Exception:
            self._sink = None
            self._io = None
            return False

    def set_volume(self, volume_pct: int):
        self.volume = max(0.0, min(1.0, float(volume_pct) / 100.0)) * 0.28

    def synthesize_chunk(self, n_samples: int, throttle: float, num_motors: int, wind_mps: float, armed: bool) -> np.ndarray:
        """Pure synthesis helper (testable headlessly without audio device)."""
        if not armed or n_samples <= 0:
            return np.zeros(max(0, n_samples), dtype=np.int16)
        thr = max(0.08, min(1.0, float(throttle)))
        # Blade-pass fundamental scales from ~62 Hz (idle) to ~245 Hz (full throttle)
        f0 = 62.0 + thr * (175.0 + (4.0 if num_motors <= 4 else -14.0))
        idx = np.arange(n_samples, dtype=np.float64)
        ph = self._phase + 2.0 * np.pi * f0 * idx / self.sr
        self._phase = float((ph[-1] + 2.0 * np.pi * f0 / self.sr) % (2.0 * np.pi))
        # Subtle rotor chorus detune + harmonic whine + wind rush
        hum = (
            0.52 * np.sin(ph)
            + 0.24 * np.sin(2.0 * ph + 0.3)
            + 0.14 * np.sin(3.0 * ph)
            + 0.08 * np.sin(1.015 * ph)
        )
        wind_amp = min(0.18, max(0.0, wind_mps) * 0.015)
        if wind_amp > 0.005:
            hum = hum + wind_amp * _noise(n_samples, self._phase * 3.1)
        amp = self.volume * (0.35 + 0.65 * thr)
        pcm = np.clip(hum * amp, -0.92, 0.92)
        return (pcm * 32767.0).astype(np.int16)

    def update(self, throttle: float, num_motors: int, wind_mps: float, armed: bool, dt: float = 0.016):
        self._last_params = (throttle, num_motors, wind_mps, armed)
        if not self.enabled or self.volume <= 0.001 or not armed:
            self._acc_dt = 0.0
            return
        self._acc_dt += max(0.0, float(dt))
        if self._acc_dt < 0.028:
            return
        chunk_dt = min(0.07, self._acc_dt)
        self._acc_dt = 0.0
        if not self._ensure_sink() or self._io is None or self._sink is None:
            return
        try:
            avail = self._sink.bytesFree()
            target = int(min(avail, max(0, int(self.sr * chunk_dt * 1.6) * 2)))
            n_samp = target // 2
            if n_samp < 64:
                return
            pcm = self.synthesize_chunk(n_samp, throttle, num_motors, wind_mps, armed)
            self._io.write(pcm.tobytes())
        except Exception as err:
            _log.debug("RotorAudioEngine update: %s", err)

    def close(self):
        if self._sink is not None:
            try:
                self._sink.stop()
            except Exception as err:
                _log.debug("RotorAudioEngine close: %s", err)
            self._sink = None
            self._io = None
