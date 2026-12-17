"""Optional ethereal canyon-reverb acoustic chime presets (pure Python stdlib synthesis)."""

from __future__ import annotations

import math
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading
import wave

SOUND_PRESETS: tuple[tuple[str, str], ...] = (
    ("glass_harp", "玻璃竖琴"),
    ("valley_bell", "空谷云钟"),
    ("celesta_mist", "钢片星光"),
    ("moon_shimmer", "月光泛音"),
)

VALID_SOUND_PRESETS: tuple[str, ...] = tuple(key for key, _ in SOUND_PRESETS)
DEFAULT_SOUND_PRESET = SOUND_PRESETS[0][0]

_SAMPLE_RATE = 22050
_CACHE_VERSION = "v4"
_WAV_HEADER_MIN_BYTES = 44
_SYNTH_LOCK = threading.Lock()
_PLAY_GENERATION = 0


def _write_wav(target_path: Path, samples: list[float]) -> Path:
    frames = bytearray()
    for s in samples:
        clamped = max(-0.95, min(0.95, s))
        frames.extend(struct.pack("<h", int(clamped * 32767)))

    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_name(
        f".{target_path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        with wave.open(str(tmp_path), "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(_SAMPLE_RATE)
            wav_file.writeframes(bytes(frames))
        os.replace(tmp_path, target_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return target_path


def _apply_tail_fade(samples: list[float], fade_seconds: float = 0.35) -> None:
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


def _apply_canyon_reverb(
    dry: list[float],
    wet: float = 0.45,
    feedback: float = 0.46,
    damp: float = 0.38,
) -> list[float]:
    """Soft diffused canyon/hall reverb via multi-tap reflections and damped comb filters."""
    n = len(dry)
    early = [0.0] * n
    taps = (
        (int(_SAMPLE_RATE * 0.067), 0.24),
        (int(_SAMPLE_RATE * 0.131), 0.18),
        (int(_SAMPLE_RATE * 0.219), 0.13),
        (int(_SAMPLE_RATE * 0.337), 0.09),
    )
    for delay, gain in taps:
        for i in range(delay, n):
            early[i] += dry[i - delay] * gain

    comb_delays = (
        int(_SAMPLE_RATE * 0.0313),
        int(_SAMPLE_RATE * 0.0379),
        int(_SAMPLE_RATE * 0.0437),
        int(_SAMPLE_RATE * 0.0521),
    )
    comb_sum = [0.0] * n
    for d in comb_delays:
        buf = [0.0] * d
        lp = 0.0
        idx = 0
        for i in range(n):
            delayed = buf[idx]
            lp = delayed * (1.0 - damp) + lp * damp
            buf[idx] = dry[i] + early[i] * 0.45 + lp * feedback
            comb_sum[i] += lp * 0.25
            idx += 1
            if idx == d:
                idx = 0

    out = [0.0] * n
    dry_gain = 1.0 - wet * 0.35
    for i in range(n):
        out[i] = dry[i] * dry_gain + (early[i] * 0.45 + comb_sum[i]) * wet
    return out


def _normalize_soft(samples: list[float], target_peak: float = 0.11) -> list[float]:
    peak = max((abs(x) for x in samples), default=0.0)
    if peak < 1e-9:
        return samples
    scale = target_peak / peak
    return [x * scale for x in samples]


def _render_glass_harp() -> list[float]:
    """Crystal glass-harp D-Lydian arpeggio with airy canyon shimmer."""
    n = int(_SAMPLE_RATE * 2.8)
    notes = (
        (0.00, 587.33, 0.42, 0.12, 1.55),
        (0.00, 589.10, 0.16, 0.15, 1.65),
        (0.00, 1174.66, 0.12, 0.14, 2.30),
        (0.24, 880.00, 0.36, 0.13, 1.45),
        (0.24, 1760.00, 0.08, 0.16, 2.60),
        (0.48, 1318.51, 0.24, 0.14, 1.40),
    )
    dry = [0.0] * n
    for i in range(n):
        t = i / _SAMPLE_RATE
        val = 0.0
        for start, freq, amp, atk, decay in notes:
            if t >= start:
                dt = t - start
                env = _cosine_attack(dt, atk) * math.exp(-decay * max(0.0, dt - atk * 0.4))
                val += amp * env * math.sin(2.0 * math.pi * freq * dt)
        dry[i] = val
    wet = _apply_canyon_reverb(dry, wet=0.46, feedback=0.48, damp=0.35)
    _apply_tail_fade(wet, 0.40)
    return _normalize_soft(wet, 0.11)


def _render_valley_bell() -> list[float]:
    """Distant tranquil double bell (G5 -> D5) dissolving into canyon echoes."""
    n = int(_SAMPLE_RATE * 3.0)
    strikes = (
        (0.00, 783.99, 0.45),
        (0.36, 587.33, 0.42),
    )
    partials = (
        (1.00, 1.00, 0.022, 1.65),
        (2.00, 0.24, 0.028, 2.80),
        (2.756, 0.06, 0.018, 4.20),
        (3.00, 0.08, 0.032, 3.60),
    )
    dry = [0.0] * n
    for i in range(n):
        t = i / _SAMPLE_RATE
        val = 0.0
        for start, base_f, base_a in strikes:
            if t >= start:
                dt = t - start
                for ratio, p_amp, atk, decay in partials:
                    env = _cosine_attack(dt, atk) * math.exp(-decay * max(0.0, dt - atk * 0.3))
                    val += base_a * p_amp * env * math.sin(2.0 * math.pi * (base_f * ratio) * dt)
        dry[i] = val
    wet = _apply_canyon_reverb(dry, wet=0.50, feedback=0.52, damp=0.40)
    _apply_tail_fade(wet, 0.45)
    return _normalize_soft(wet, 0.115)


def _render_celesta_mist() -> list[float]:
    """Airy ascending 3-note celesta sparkle (E5 -> B5 -> F#6) in soft mist."""
    n = int(_SAMPLE_RATE * 2.7)
    notes = (
        (0.00, 659.25, 0.42),
        (0.17, 987.77, 0.36),
        (0.36, 1479.98, 0.26),
    )
    dry = [0.0] * n
    for i in range(n):
        t = i / _SAMPLE_RATE
        val = 0.0
        for start, freq, amp in notes:
            if t >= start:
                dt = t - start
                env1 = _cosine_attack(dt, 0.014) * math.exp(-2.5 * max(0.0, dt - 0.005))
                env2 = _cosine_attack(dt, 0.010) * math.exp(-5.8 * max(0.0, dt - 0.003))
                val += amp * (
                    env1 * math.sin(2.0 * math.pi * freq * dt)
                    + 0.22 * env2 * math.sin(2.0 * math.pi * freq * 2.0 * dt)
                    + 0.05 * env2 * math.sin(2.0 * math.pi * freq * 4.0 * dt)
                )
        dry[i] = val
    wet = _apply_canyon_reverb(dry, wet=0.45, feedback=0.46, damp=0.32)
    _apply_tail_fade(wet, 0.38)
    return _normalize_soft(wet, 0.11)


def _render_moon_shimmer() -> list[float]:
    """Floating meditative harmonic halo (A4 + E5 + B5) with zero harsh transient."""
    n = int(_SAMPLE_RATE * 3.1)
    partials = (
        (0.00, 440.00, 0.32, 0.24, 1.25),
        (0.00, 441.35, 0.18, 0.28, 1.30),
        (0.12, 659.25, 0.28, 0.26, 1.35),
        (0.28, 987.77, 0.22, 0.24, 1.50),
        (0.28, 1975.53, 0.05, 0.30, 2.20),
    )
    dry = [0.0] * n
    for i in range(n):
        t = i / _SAMPLE_RATE
        val = 0.0
        for start, freq, amp, atk, decay in partials:
            if t >= start:
                dt = t - start
                env = _cosine_attack(dt, atk) * math.exp(-decay * max(0.0, dt - atk * 0.45))
                val += amp * env * math.sin(2.0 * math.pi * freq * dt)
        dry[i] = val
    wet = _apply_canyon_reverb(dry, wet=0.52, feedback=0.50, damp=0.42)
    _apply_tail_fade(wet, 0.48)
    return _normalize_soft(wet, 0.105)


def _synthesize_preset(preset: str, target_path: Path) -> Path:
    renderers = {
        "glass_harp": _render_glass_harp,
        "valley_bell": _render_valley_bell,
        "celesta_mist": _render_celesta_mist,
        "moon_shimmer": _render_moon_shimmer,
    }
    renderer = renderers.get(preset, _render_glass_harp)
    return _write_wav(target_path, renderer())


def _synthesize_warm_chime(target_path: Path) -> Path:
    """Backward-compatible helper synthesizing the default ethereal chime preset."""
    return _synthesize_preset(DEFAULT_SOUND_PRESET, target_path)


def _cache_path_for(preset: str) -> Path:
    safe_key = preset if preset in VALID_SOUND_PRESETS else DEFAULT_SOUND_PRESET
    return Path(tempfile.gettempdir()) / f"eyecare_chime_{_CACHE_VERSION}_{safe_key}.wav"


def _is_valid_wav_cache(wav_path: Path) -> bool:
    try:
        return wav_path.exists() and wav_path.stat().st_size > _WAV_HEADER_MIN_BYTES
    except OSError:
        return False


def _play_wav_file(wav_path: Path) -> None:
    import winsound

    winsound.PlaySound(
        str(wav_path),
        winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
    )


def play_soft_chime(preset: str = DEFAULT_SOUND_PRESET) -> None:
    """Play the selected ethereal chime asynchronously on Windows."""
    global _PLAY_GENERATION
    if sys.platform != "win32":
        return
    try:
        safe_key = preset if preset in VALID_SOUND_PRESETS else DEFAULT_SOUND_PRESET
        wav_path = _cache_path_for(safe_key)
        _PLAY_GENERATION += 1
        gen = _PLAY_GENERATION

        if _is_valid_wav_cache(wav_path):
            _play_wav_file(wav_path)
            return

        def _worker() -> None:
            try:
                with _SYNTH_LOCK:
                    if not _is_valid_wav_cache(wav_path):
                        _synthesize_preset(safe_key, wav_path)
                if gen == _PLAY_GENERATION:
                    _play_wav_file(wav_path)
            except Exception:
                pass

        threading.Thread(target=_worker, name=f"eyecare-sound-{safe_key}", daemon=True).start()
    except Exception:
        pass
