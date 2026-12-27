"""Unit tests for WAV chime synthesis, PCM resampling/stitching, and AudioClipStore."""

from __future__ import annotations

import io
import math
import struct
import wave

import pytest

from custom_components.sonos_intercom.audio_store import AudioClipStore
from custom_components.sonos_intercom.chime import (
    build_announcement_wav,
    extract_normalized_pcm,
    synthesize_chime_wav,
    wrap_pcm_as_wav,
)
from custom_components.sonos_intercom.const import (
    CHIME_DINNER_BELL,
    CHIME_DOORBELL,
    CHIME_GENTLE,
    CHIME_NONE,
    TARGET_SAMPLE_RATE,
)


def _make_sample_speech_wav(
    sample_rate: int = 44100, channels: int = 2, duration_sec: float = 0.6
) -> bytes:
    """Generate a synthetic stereo 44.1kHz WAV clip simulating a browser upload."""
    nframes = int(sample_rate * duration_sec)
    buf = bytearray()
    for i in range(nframes):
        val = int(7500 * math.sin(2.0 * math.pi * 440.0 * (i / sample_rate)))
        frame = struct.pack("<h", val) * channels
        buf.extend(frame)

    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))
    return out.getvalue()


@pytest.mark.parametrize(
    "style,min_duration",
    [
        (CHIME_GENTLE, 1.0),
        (CHIME_DOORBELL, 1.2),
        (CHIME_DINNER_BELL, 1.3),
        (CHIME_NONE, 0.2),
    ],
)
def test_synthesize_chime_wav_formats(style: str, min_duration: float) -> None:
    """Verify every chime style produces a valid 24kHz 16-bit mono RIFF WAVE."""
    wav_bytes, duration = synthesize_chime_wav(style)
    assert wav_bytes[:4] == b"RIFF"
    assert wav_bytes[8:12] == b"WAVE"
    assert duration >= min_duration

    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.setsampwidth if False else wf.getsampwidth() == 2
        assert wf.getframerate() == TARGET_SAMPLE_RATE


def test_resample_and_stitch_push_to_talk_wav() -> None:
    """Verify stereo 44.1kHz speech WAV is normalized, resampled, and stitched with chime."""
    speech_wav = _make_sample_speech_wav(sample_rate=44100, channels=2, duration_sec=0.5)
    combined_wav, total_dur = build_announcement_wav(
        speech_wav, chime_style=CHIME_GENTLE
    )
    # Gentle chime (~1.24s) + 0.5s speech + 0.18s tail ~= 1.92s
    assert 1.80 <= total_dur <= 2.10

    with wave.open(io.BytesIO(combined_wav), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == TARGET_SAMPLE_RATE
        frames = wf.readframes(wf.getnframes())

    # First 200ms should be wake-up silence so sleeping Sonos amps don't clip speech
    wake_samples = struct.unpack_from("<200h", frames, 0)
    assert all(s == 0 for s in wake_samples)

    # Peak audio after wake-up silence must be non-silent
    all_samples = struct.unpack(f"<{len(frames) // 2}h", frames)
    assert max(abs(s) for s in all_samples) > 15000


def test_reject_invalid_wav_bytes() -> None:
    """Ensure non-WAV payloads raise ValueError cleanly."""
    with pytest.raises(ValueError, match="RIFF WAVE"):
        extract_normalized_pcm(b"not-a-valid-wav-file-at-all")


def test_audio_clip_store_ring_buffer_and_ttl() -> None:
    """Verify AudioClipStore tokens, voice stitching, and max_items eviction."""
    store = AudioClipStore(ttl_seconds=300, max_items=3)
    speech_wav = _make_sample_speech_wav(sample_rate=16000, channels=1, duration_sec=0.35)

    clips = [store.store_voice_upload(speech_wav, CHIME_DOORBELL) for _ in range(4)]
    # Oldest clip should be evicted when max_items=3 is exceeded
    assert store.get_clip(clips[0].token) is None
    for recent in clips[1:]:
        fetched = store.get_clip(recent.token)
        assert fetched is not None
        assert fetched.wav_bytes[:4] == b"RIFF"

    # Cached chime lookup
    chime_bytes, chime_dur = store.get_chime(CHIME_DINNER_BELL)
    assert chime_bytes[:4] == b"RIFF"
    assert chime_dur > 1.0


def test_wrap_pcm_empty_safe() -> None:
    """Verify empty PCM still produces a valid 44-byte WAV header."""
    wav_bytes, dur = wrap_pcm_as_wav(b"")
    assert len(wav_bytes) == 44
    assert dur == 0.0
