"""WAV chime synthesis and PCM audio processing for Sonos Intercom.

Uses only the Python standard library so zero third-party binary packages or
FFmpeg calls are required for chime generation and Push-to-Talk WAV stitching.
"""

from __future__ import annotations

import io
import math
import struct
import wave

from .const import (
    CHIME_DINNER_BELL,
    CHIME_DOORBELL,
    CHIME_GENTLE,
    CHIME_NONE,
    TARGET_SAMPLE_RATE,
)

MAX_CLIP_DURATION_SECONDS = 60.0


def _silence_pcm(duration_sec: float, sample_rate: int = TARGET_SAMPLE_RATE) -> bytes:
    """Return 16-bit mono PCM silence for the given duration."""
    num_samples = max(0, int(round(duration_sec * sample_rate)))
    return b"\x00\x00" * num_samples


def _render_tone(
    freq_hz: float,
    duration_sec: float,
    amplitude: float = 0.42,
    sample_rate: int = TARGET_SAMPLE_RATE,
    decay_rate: float = 3.8,
) -> list[float]:
    """Render a warm chime note with soft attack, harmonic overtones, and decay."""
    num_samples = max(1, int(round(duration_sec * sample_rate)))
    attack_samples = max(1, int(round(0.012 * sample_rate)))
    fade_out_samples = max(1, int(round(0.025 * sample_rate)))
    samples: list[float] = []

    two_pi = 2.0 * math.pi
    for i in range(num_samples):
        t = i / sample_rate
        if i < attack_samples:
            attack = 0.5 * (1.0 - math.cos(math.pi * i / attack_samples))
        else:
            attack = 1.0

        envelope = attack * math.exp(-decay_rate * t)
        if i > num_samples - fade_out_samples:
            rem = (num_samples - i) / fade_out_samples
            envelope *= max(0.0, rem)

        # Fundamental + gentle 2nd and 3rd harmonic bell overtones
        signal = (
            0.74 * math.sin(two_pi * freq_hz * t)
            + 0.19 * math.sin(two_pi * (freq_hz * 2.0) * t) * math.exp(-2.0 * t)
            + 0.07 * math.sin(two_pi * (freq_hz * 3.0) * t) * math.exp(-4.0 * t)
        )
        samples.append(amplitude * envelope * signal)

    return samples


def _mix_notes(
    notes: list[tuple[float, float, float, float]],
    total_duration: float,
    sample_rate: int = TARGET_SAMPLE_RATE,
) -> bytes:
    """Mix overlapping notes (start_sec, freq_hz, dur_sec, amp) into 16-bit PCM."""
    total_samples = max(1, int(round(total_duration * sample_rate)))
    buf = [0.0] * total_samples

    for start_sec, freq_hz, dur_sec, amp in notes:
        offset = max(0, int(round(start_sec * sample_rate)))
        rendered = _render_tone(freq_hz, dur_sec, amplitude=amp, sample_rate=sample_rate)
        for idx, val in enumerate(rendered):
            pos = offset + idx
            if pos >= total_samples:
                break
            buf[pos] += val

    pcm = bytearray(total_samples * 2)
    for idx, sample in enumerate(buf):
        clamped = max(-0.95, min(0.95, sample))
        struct.pack_into("<h", pcm, idx * 2, int(round(clamped * 32767)))
    return bytes(pcm)


def synthesize_chime_pcm(
    style: str,
    sample_rate: int = TARGET_SAMPLE_RATE,
    include_wake_silence: bool = True,
) -> bytes:
    """Synthesize a pleasant pre-announcement chime as 16-bit mono PCM.

    Includes a short 240 ms wake-up silence lead-in by default so sleeping
    Sonos amplifiers wake cleanly without clipping the first chime note.
    """
    if style == CHIME_NONE:
        return _silence_pcm(0.24, sample_rate) if include_wake_silence else b""

    lead_in = _silence_pcm(0.24, sample_rate) if include_wake_silence else b""
    tail_pause = _silence_pcm(0.16, sample_rate)

    if style == CHIME_DOORBELL:
        # Classic warm Ding-Dong (E5 -> C5)
        notes = [
            (0.00, 659.25, 0.55, 0.45),
            (0.30, 523.25, 0.75, 0.45),
        ]
        body = _mix_notes(notes, total_duration=1.05, sample_rate=sample_rate)
    elif style == CHIME_DINNER_BELL:
        # Bright 3-note rising triad (C5 -> E5 -> G5 -> C6 shimmer)
        notes = [
            (0.00, 523.25, 0.42, 0.38),
            (0.16, 659.25, 0.45, 0.40),
            (0.32, 783.99, 0.55, 0.42),
            (0.48, 1046.50, 0.68, 0.36),
        ]
        body = _mix_notes(notes, total_duration=1.18, sample_rate=sample_rate)
    else:
        # Default CHIME_GENTLE: warm two-note ascending fifth (F5 -> C6)
        notes = [
            (0.00, 587.33, 0.45, 0.40),
            (0.19, 880.00, 0.62, 0.42),
        ]
        body = _mix_notes(notes, total_duration=0.84, sample_rate=sample_rate)

    return lead_in + body + tail_pause


def wrap_pcm_as_wav(pcm_bytes: bytes, sample_rate: int = TARGET_SAMPLE_RATE) -> tuple[bytes, float]:
    """Wrap 16-bit mono PCM bytes into a standard RIFF WAVE file and return (wav, duration)."""
    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    num_frames = len(pcm_bytes) // 2
    duration = num_frames / float(sample_rate) if sample_rate > 0 else 0.0
    return out.getvalue(), duration


def synthesize_chime_wav(
    style: str = CHIME_GENTLE,
    sample_rate: int = TARGET_SAMPLE_RATE,
) -> tuple[bytes, float]:
    """Return (wav_bytes, duration_seconds) for a standalone chime."""
    pcm = synthesize_chime_pcm(style, sample_rate=sample_rate, include_wake_silence=True)
    return wrap_pcm_as_wav(pcm, sample_rate=sample_rate)


def _decode_frames_to_mono_floats(
    raw_frames: bytes, nchannels: int, sampwidth: int
) -> list[float]:
    """Decode 8/16/24/32-bit PCM frames into normalized mono float samples [-1.0, 1.0]."""
    frame_stride = nchannels * sampwidth
    if frame_stride <= 0:
        raise ValueError("Invalid WAV channel or sample width")

    num_frames = len(raw_frames) // frame_stride
    mono: list[float] = [0.0] * num_frames

    for f_idx in range(num_frames):
        base = f_idx * frame_stride
        acc = 0.0
        for ch in range(nchannels):
            pos = base + ch * sampwidth
            if sampwidth == 1:
                # 8-bit WAV is unsigned [0..255]
                val = (raw_frames[pos] - 128) / 128.0
            elif sampwidth == 2:
                (ival,) = struct.unpack_from("<h", raw_frames, pos)
                val = ival / 32768.0
            elif sampwidth == 3:
                b0, b1, b2 = raw_frames[pos], raw_frames[pos + 1], raw_frames[pos + 2]
                ival = b0 | (b1 << 8) | (b2 << 16)
                if ival & 0x800000:
                    ival -= 0x1000000
                val = ival / 8388608.0
            elif sampwidth == 4:
                (ival,) = struct.unpack_from("<i", raw_frames, pos)
                val = ival / 2147483648.0
            else:
                raise ValueError(f"Unsupported WAV sample width: {sampwidth}")
            acc += val
        mono[f_idx] = acc / nchannels

    return mono


def _resample_linear(samples: list[float], src_rate: int, dst_rate: int) -> list[float]:
    """Linearly resample mono float audio from src_rate to dst_rate."""
    if not samples or src_rate == dst_rate:
        return samples
    ratio = src_rate / float(dst_rate)
    out_len = max(1, int(round(len(samples) / ratio)))
    last_idx = len(samples) - 1
    out: list[float] = [0.0] * out_len
    for i in range(out_len):
        src_pos = i * ratio
        idx0 = int(src_pos)
        if idx0 >= last_idx:
            out[i] = samples[last_idx]
        else:
            frac = src_pos - idx0
            out[i] = samples[idx0] * (1.0 - frac) + samples[idx0 + 1] * frac
    return out


def extract_normalized_pcm(
    wav_bytes: bytes,
    target_rate: int = TARGET_SAMPLE_RATE,
    normalize_gain: bool = True,
) -> bytes:
    """Validate an uploaded WAV clip and convert to 16-bit mono PCM at target_rate."""
    if len(wav_bytes) < 44 or wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
        raise ValueError("Audio payload must be a valid RIFF WAVE file")

    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        nchannels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        nframes = wf.getnframes()

        if nchannels < 1 or nchannels > 2:
            raise ValueError(f"Unsupported channel count: {nchannels}")
        if framerate < 8000 or framerate > 96000:
            raise ValueError(f"Unsupported sample rate: {framerate}")

        max_frames = int(MAX_CLIP_DURATION_SECONDS * framerate)
        frames_to_read = min(nframes, max_frames)
        raw_frames = wf.readframes(frames_to_read)

    mono = _decode_frames_to_mono_floats(raw_frames, nchannels, sampwidth)
    resampled = _resample_linear(mono, framerate, target_rate)

    # Gentle peak normalization for quiet mobile microphone recordings
    if normalize_gain and resampled:
        peak = max(abs(s) for s in resampled)
        if 0.02 < peak < 0.80:
            gain = min(3.5, 0.82 / peak)
            resampled = [s * gain for s in resampled]

    pcm = bytearray(len(resampled) * 2)
    for idx, sample in enumerate(resampled):
        clamped = max(-0.98, min(0.98, sample))
        struct.pack_into("<h", pcm, idx * 2, int(round(clamped * 32767)))
    return bytes(pcm)


def build_announcement_wav(
    speech_wav_bytes: bytes,
    chime_style: str = CHIME_GENTLE,
    sample_rate: int = TARGET_SAMPLE_RATE,
    normalize_speech: bool = True,
) -> tuple[bytes, float]:
    """Stitch [wake lead-in + optional chime + speech WAV + tail silence] into one WAV.

    Combining the chime and voice clip into a single WAV file lets Sonos play
    the entire announcement in a single ``media_player.play_media`` overlay call
    with zero clipped words and without double-ducking background music.
    """
    chime_pcm = synthesize_chime_pcm(
        chime_style, sample_rate=sample_rate, include_wake_silence=True
    )
    speech_pcm = extract_normalized_pcm(
        speech_wav_bytes, target_rate=sample_rate, normalize_gain=normalize_speech
    )
    tail_pcm = _silence_pcm(0.18, sample_rate=sample_rate)
    return wrap_pcm_as_wav(chime_pcm + speech_pcm + tail_pcm, sample_rate=sample_rate)
