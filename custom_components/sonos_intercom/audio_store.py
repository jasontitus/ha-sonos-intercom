"""Ephemeral token-secured audio clip store and HTTP views for Sonos playback."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import logging
import secrets
import time

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant

from .chime import build_announcement_wav, synthesize_chime_wav
from .const import (
    API_CHIME_PATH,
    API_CLIP_PATH,
    API_UPLOAD_PATH,
    CHIME_GENTLE,
    CHIME_NONE,
    CHIME_STYLES,
    CLIP_TTL_SECONDS,
    DOMAIN,
    MAX_CACHED_CLIPS,
    MAX_UPLOAD_BYTES,
)

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class StoredClip:
    """In-memory ephemeral WAV clip served to Sonos speakers on the LAN."""

    token: str
    wav_bytes: bytes
    duration: float
    created_at: float


class AudioClipStore:
    """Ring-buffered ephemeral store for Push-to-Talk and stitched TTS WAV clips."""

    def __init__(
        self,
        ttl_seconds: int = CLIP_TTL_SECONDS,
        max_items: int = MAX_CACHED_CLIPS,
    ) -> None:
        """Initialize the clip store."""
        self._ttl = ttl_seconds
        self._max_items = max_items
        self._clips: OrderedDict[str, StoredClip] = OrderedDict()
        self._chime_cache: dict[str, tuple[bytes, float]] = {}

    def prune(self) -> None:
        """Remove expired or overflow clips."""
        now = time.monotonic()
        expired = [
            token
            for token, clip in self._clips.items()
            if (now - clip.created_at) > self._ttl
        ]
        for token in expired:
            self._clips.pop(token, None)
        while len(self._clips) > self._max_items:
            self._clips.popitem(last=False)

    def store_wav(self, wav_bytes: bytes, duration: float) -> StoredClip:
        """Store a ready-to-play WAV payload under a cryptographic token."""
        self.prune()
        token = secrets.token_urlsafe(24)
        clip = StoredClip(
            token=token,
            wav_bytes=wav_bytes,
            duration=duration,
            created_at=time.monotonic(),
        )
        self._clips[token] = clip
        return clip

    def store_voice_upload(
        self, raw_wav_bytes: bytes, chime_style: str = CHIME_GENTLE
    ) -> StoredClip:
        """Normalize an uploaded Push-to-Talk WAV, prepend chime, and store."""
        wav_bytes, duration = build_announcement_wav(
            raw_wav_bytes,
            chime_style=chime_style,
            normalize_speech=True,
        )
        return self.store_wav(wav_bytes, duration)

    def get_clip(self, token: str) -> StoredClip | None:
        """Retrieve an unexpired clip by token."""
        self.prune()
        return self._clips.get(token)

    def get_chime(self, style: str) -> tuple[bytes, float]:
        """Return cached (wav_bytes, duration) for a named chime style."""
        normalized = style if style in CHIME_STYLES else CHIME_GENTLE
        if normalized not in self._chime_cache:
            self._chime_cache[normalized] = synthesize_chime_wav(normalized)
        return self._chime_cache[normalized]


class SonosIntercomUploadView(HomeAssistantView):
    """Authenticated endpoint for the Lovelace card to upload Push-to-Talk WAV clips."""

    url = API_UPLOAD_PATH
    name = f"api:{DOMAIN}:upload_clip"
    requires_auth = True

    def __init__(self, store: AudioClipStore) -> None:
        """Initialize upload view."""
        self._store = store

    async def post(self, request: web.Request) -> web.Response:
        """Accept raw audio/wav body or multipart form upload and optionally broadcast."""
        hass: HomeAssistant = request.app["hass"]
        content_type = request.headers.get("Content-Type", "")

        chime_style = request.query.get("chime", CHIME_GENTLE)
        if chime_style not in CHIME_STYLES:
            chime_style = CHIME_GENTLE

        raw_bytes: bytes | None = None
        if "multipart/form-data" in content_type:
            reader = await request.multipart()
            while part := await reader.next():
                if part.name == "file" or part.name == "audio":
                    buf = bytearray()
                    while chunk := await part.read_chunk(65536):
                        buf.extend(chunk)
                        if len(buf) > MAX_UPLOAD_BYTES:
                            return self.json_message(
                                "Voice clip exceeds maximum size (10 MB)",
                                status_code=413,
                            )
                    raw_bytes = bytes(buf)
                elif part.name == "chime":
                    val = (await part.text()).strip()
                    if val in CHIME_STYLES:
                        chime_style = val
        else:
            if request.content_length and request.content_length > MAX_UPLOAD_BYTES:
                return self.json_message(
                    "Voice clip exceeds maximum size (10 MB)",
                    status_code=413,
                )
            buf = bytearray()
            async for chunk in request.content.iter_chunked(65536):
                buf.extend(chunk)
                if len(buf) > MAX_UPLOAD_BYTES:
                    return self.json_message(
                        "Voice clip exceeds maximum size (10 MB)",
                        status_code=413,
                    )
            raw_bytes = bytes(buf)

        if not raw_bytes:
            return self.json_message("Missing WAV audio payload", status_code=400)

        # Store raw clip with requested chime stitched directly in front
        try:
            clip = await hass.async_add_executor_job(
                self._store.store_voice_upload, raw_bytes, chime_style
            )
        except ValueError as err:
            _LOGGER.warning("Rejected invalid intercom WAV upload: %s", err)
            return self.json_message(str(err), status_code=400)

        return self.json(
            {
                "token": clip.token,
                "duration": round(clip.duration, 2),
                "chime_included": chime_style != CHIME_NONE,
                "path": f"/api/{DOMAIN}/clips/{clip.token}.wav",
            }
        )


class SonosIntercomClipStreamView(HomeAssistantView):
    """Token-authenticated LAN audio stream endpoint fetched directly by Sonos speakers."""

    url = API_CLIP_PATH
    name = f"api:{DOMAIN}:clip_stream"
    requires_auth = False

    def __init__(self, store: AudioClipStore) -> None:
        """Initialize clip stream view."""
        self._store = store

    async def head(self, request: web.Request, token: str) -> web.Response:
        """Respond to Sonos UPnP HEAD probe with WAV headers."""
        clip = self._store.get_clip(token)
        if clip is None:
            return web.Response(status=404)
        return web.Response(
            status=200,
            headers={
                "Content-Type": "audio/wav",
                "Content-Length": str(len(clip.wav_bytes)),
                "Accept-Ranges": "none",
                "Cache-Control": "no-store",
            },
        )

    async def get(self, request: web.Request, token: str) -> web.Response:
        """Stream the stored WAV clip to the Sonos speaker."""
        clip = self._store.get_clip(token)
        if clip is None:
            return web.Response(status=404, text="Clip expired or not found")
        return web.Response(
            status=200,
            body=clip.wav_bytes,
            headers={
                "Content-Type": "audio/wav",
                "Content-Length": str(len(clip.wav_bytes)),
                "Accept-Ranges": "none",
                "Cache-Control": "no-store",
            },
        )


class SonosIntercomChimeStreamView(HomeAssistantView):
    """LAN audio stream endpoint for standalone pre-announcement chimes."""

    url = API_CHIME_PATH
    name = f"api:{DOMAIN}:chime_stream"
    requires_auth = False

    def __init__(self, store: AudioClipStore) -> None:
        """Initialize chime stream view."""
        self._store = store

    async def head(self, request: web.Request, style: str) -> web.Response:
        """Respond to Sonos UPnP HEAD probe for chimes."""
        if style not in CHIME_STYLES or style == CHIME_NONE:
            return web.Response(status=404)
        hass: HomeAssistant = request.app["hass"]
        wav_bytes, _ = await hass.async_add_executor_job(self._store.get_chime, style)
        return web.Response(
            status=200,
            headers={
                "Content-Type": "audio/wav",
                "Content-Length": str(len(wav_bytes)),
                "Cache-Control": "public, max-age=3600",
            },
        )

    async def get(self, request: web.Request, style: str) -> web.Response:
        """Stream synthesized chime WAV to Sonos speaker."""
        if style not in CHIME_STYLES or style == CHIME_NONE:
            return web.Response(status=404, text="Unknown chime style")
        hass: HomeAssistant = request.app["hass"]
        wav_bytes, _ = await hass.async_add_executor_job(self._store.get_chime, style)
        return web.Response(
            status=200,
            body=wav_bytes,
            headers={
                "Content-Type": "audio/wav",
                "Content-Length": str(len(wav_bytes)),
                "Cache-Control": "public, max-age=3600",
            },
        )
