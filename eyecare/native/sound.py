"""Optional whisper-soft acoustic chime presets (pure Python stdlib synthesis)."""

from __future__ import annotations

import math
from pathlib import Path
import struct
import sys
import tempfile
import wave

SOUND_PRESETS: tuple[tuple[str, str], ...] = (
    ("warm_chord", "暖音"),
    ("singing_bowl", "颂钵"),
    ("water_drop", "晨露"),
    ("bamboo_chime", "风铃"),
)

VALID_SOUND_PRESETS: tuple[str, ...] = tuple(key for key, _ in SOUND_PRESETS)

_SAMPLE_RATE = 22050
_CACHE_VERSION = "v3"


def _write_wav(target_path: Path, samples: list[float]) -> Path:
    frames = bytearray()
    for s in samples:
        clamped = max(-0.95, min(0.95, s))
        frames.extend(struct.pack("<h", int(clamped * 32767)))

    target_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target_path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(_SAMPLE_RATE)
        wav_file.writeframes(bytes(frames))
    return target_path


def _apply_tail_fade(samples: list[float], fade_seconds: float = 0.20) -> None:
    fade_len = min(len(samples), int(_SAMPLE_RATE * fade_seconds))
    if fade_len <= 1:
        return
    start_idx = len(samples) - fade_len
    for j in range(fade_len):
        t = j / (fade_len - 1)
        samples[start_idx + j] *= 0.5 + 0.5 * math.cos(math.pi * t)


def _cosine_attack(dt: float, attack_sec: float) -> float:
    if dt >= attack_sec:
        return 1.0
    return 0.5 - 0.5 * math.cos(math.pi * dt / max(1e-6, attack_sec))


def _render_warm_chord() -> list[float]:
    """Velvety felt-kalimba open Gmaj chord (G4 -> B4 + D5)."""
    duration = 1.60
    n = int(_SAMPLE_RATE * duration)
    notes = [
        (0.00, 392.00, 0.0490, 0.065, 2.35),
        (0.00, 784.00, 0.0063, 0.090, 4.20),
        (0.24, 493.88, 0.0406, 0.075, 2.15),
        (0.32, 587.33, 0.0294, 0.095, 1.95),
    ]
    out = [0.0] * n
    for i in range(n):
        t = i / _SAMPLE_RATE
        val = 0.0
        for start, freq, amp, atk, decay in notes:
            if t >= start:
                dt = t - start
                env = _cosine_attack(dt, atk) * math.exp(-decay * max(0.0, dt - atk * 0.35))
                val += amp * env * math.sin(2.0 * math.pi * freq * dt)
        out[i] = val
    _apply_tail_fade(out, 0.22)
    return out


def _render_singing_bowl() -> list[float]:
    """Calm meditation singing bowl with warm gentle beating shimmer (E4)."""
    duration = 2.15
    n = int(_SAMPLE_RATE * duration)
    partials = [
        # Subtle 1.8Hz acoustic beating between 329.63 & 331.43 creates natural warmth
        (329.63, 0.036, 0.14, 1.35),
        (331.43, 0.024, 0.16, 1.45),
        (659.25, 0.009, 0.18, 2.40),
        (987.77, 0.003, 0.20, 3.40),
    ]
    out = [0.0] * n
    for i in range(n):
        t = i / _SAMPLE_RATE
        val = 0.0
        for freq, amp, atk, decay in partials:
            env = _cosine_attack(t, atk) * math.exp(-decay * max(0.0, t - atk * 0.4))
            val += amp * env * math.sin(2.0 * math.pi * freq * t)
        out[i] = val
    _apply_tail_fade(out, 0.35)
    return out


def _render_water_drop() -> list[float]:
    """Soft morning-dew double droplet with gentle upward pitch glide."""
    duration = 1.15
    n = int(_SAMPLE_RATE * duration)
    drops = [
        # (start_sec, f_start, f_end, glide_tau, amp, atk, decay)
        (0.00, 480.0, 690.0, 0.085, 0.056, 0.022, 7.2),
        (0.26, 580.0, 810.0, 0.090, 0.044, 0.024, 6.6),
    ]
    out = [0.0] * n
    for start, f0, f1, tau, amp, atk, decay in drops:
        phase = 0.0
        start_idx = int(start * _SAMPLE_RATE)
        for i in range(start_idx, n):
            dt = (i - start_idx) / _SAMPLE_RATE
            # Smooth asymptotic upward frequency glide mimics a calm water droplet
            inst_freq = f0 + (f1 - f0) * (1.0 - math.exp(-dt / tau))
            phase += 2.0 * math.pi * inst_freq / _SAMPLE_RATE
            env = _cosine_attack(dt, atk) * math.exp(-decay * max(0.0, dt - atk * 0.3))
            out[i] += amp * env * math.sin(phase)
    _apply_tail_fade(out, 0.16)
    return out


def _render_bamboo_chime() -> list[float]:
    """Airy pentatonic window wind-chime (D5 -> E5 -> A4) with woody mellow decay."""
    duration = 1.75
    n = int(_SAMPLE_RATE * duration)
    notes = [
        (0.00, 587.33, 0.040, 0.038, 3.1),  # D5
        (0.20, 659.25, 0.036, 0.042, 2.9),  # E5
        (0.44, 440.00, 0.048, 0.055, 2.2),  # A4 warm resting note
        (0.44, 880.00, 0.006, 0.070, 4.4),  # A5 airy whisper
    ]
    out = [0.0] * n
    for i in range(n):
        t = i / _SAMPLE_RATE
        val = 0.0
        for start, freq, amp, atk, decay in notes:
            if t >= start:
                dt = t - start
                env = _cosine_attack(dt, atk) * math.exp(-decay * max(0.0, dt - atk * 0.35))
                val += amp * env * math.sin(2.0 * math.pi * freq * dt)
        out[i] = val
    _apply_tail_fade(out, 0.25)
    return out


def _synthesize_preset(preset: str, target_path: Path) -> Path:
    renderers = {
        "warm_chord": _render_warm_chord,
        "singing_bowl": _render_singing_bowl,
        "water_drop": _render_water_drop,
        "bamboo_chime": _render_bamboo_chime,
    }
    renderer = renderers.get(preset, _render_warm_chord)
    return _write_wav(target_path, renderer())


def _synthesize_warm_chime(target_path: Path) -> Path:
    """Backward-compatible helper synthesizing the default warm chord preset."""
    return _synthesize_preset("warm_chord", target_path)


def _cache_path_for(preset: str) -> Path:
    safe_key = preset if preset in VALID_SOUND_PRESETS else "warm_chord"
    return Path(tempfile.gettempdir()) / f"eyecare_chime_{_CACHE_VERSION}_{safe_key}.wav"


def play_soft_chime(preset: str = "warm_chord") -> None:
    """Play the selected whisper-soft chime asynchronously on Windows."""
    if sys.platform != "win32":
        return
    try:
        import winsound

        safe_key = preset if preset in VALID_SOUND_PRESETS else "warm_chord"
        wav_path = _cache_path_for(safe_key)
        if not wav_path.exists():
            _synthesize_preset(safe_key, wav_path)
        winsound.PlaySound(
            str(wav_path),
            winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
        )
    except Exception:
        pass
