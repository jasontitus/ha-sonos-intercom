"""Lightweight Home Assistant module stubs for fast standalone unit testing."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
import sys
import types
from typing import Any


def _install_ha_stubs_if_needed() -> None:
    """Install minimal homeassistant.* stubs if full HA Core is not installed."""
    try:
        import homeassistant  # noqa: F401
        return
    except ImportError:
        pass

    ha = types.ModuleType("homeassistant")
    sys.modules["homeassistant"] = ha

    # homeassistant.const
    ha_const = types.ModuleType("homeassistant.const")
    ha_const.ATTR_ENTITY_ID = "entity_id"
    ha_const.PERCENTAGE = "%"

    class Platform(StrEnum):
        NUMBER = "number"
        SELECT = "select"
        SENSOR = "sensor"

    ha_const.Platform = Platform
    sys.modules["homeassistant.const"] = ha_const

    # homeassistant.exceptions
    ha_exc = types.ModuleType("homeassistant.exceptions")

    class HomeAssistantError(Exception):
        pass

    class ServiceValidationError(HomeAssistantError):
        pass

    ha_exc.HomeAssistantError = HomeAssistantError
    ha_exc.ServiceValidationError = ServiceValidationError
    sys.modules["homeassistant.exceptions"] = ha_exc

    # homeassistant.core
    ha_core = types.ModuleType("homeassistant.core")

    def callback(func):
        return func

    @dataclass
    class ServiceCall:
        domain: str
        service: str
        data: dict[str, Any] = field(default_factory=dict)

    class HomeAssistant:
        pass

    ha_core.callback = callback
    ha_core.ServiceCall = ServiceCall
    ha_core.HomeAssistant = HomeAssistant
    sys.modules["homeassistant.core"] = ha_core

    # homeassistant.config_entries
    ha_ce = types.ModuleType("homeassistant.config_entries")

    class ConfigEntryState(StrEnum):
        LOADED = "loaded"
        NOT_LOADED = "not_loaded"

    @dataclass
    class ConfigEntry:
        entry_id: str = "test_entry_1"
        data: dict[str, Any] = field(default_factory=dict)
        options: dict[str, Any] = field(default_factory=dict)
        state: ConfigEntryState = ConfigEntryState.LOADED

    class ConfigFlow:
        def __init_subclass__(cls, domain: str | None = None, **kwargs: Any) -> None:
            super().__init_subclass__(**kwargs)
            cls._domain = domain

        async def async_set_unique_id(self, uid: str) -> None:
            self._unique_id = uid

        def _abort_if_unique_id_configured(self) -> None:
            return None

        def async_create_entry(self, *, title: str, data: dict[str, Any]) -> dict[str, Any]:
            return {"type": "create_entry", "title": title, "data": data}

        def async_show_form(
            self, *, step_id: str, data_schema: Any, errors: dict[str, str] | None = None
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }

    class OptionsFlow:
        config_entry: ConfigEntry

        def async_create_entry(self, *, title: str, data: dict[str, Any]) -> dict[str, Any]:
            return {"type": "create_entry", "title": title, "data": data}

        def async_show_form(
            self, *, step_id: str, data_schema: Any, errors: dict[str, str] | None = None
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }

    ha_ce.ConfigEntry = ConfigEntry
    ha_ce.ConfigEntryState = ConfigEntryState
    ha_ce.ConfigFlow = ConfigFlow
    ha_ce.ConfigFlowResult = dict
    ha_ce.OptionsFlow = OptionsFlow
    sys.modules["homeassistant.config_entries"] = ha_ce

    # homeassistant.util & dt
    ha_util = types.ModuleType("homeassistant.util")
    ha_dt = types.ModuleType("homeassistant.util.dt")
    ha_dt.utcnow = lambda: datetime.now(UTC)
    ha_util.dt = ha_dt
    sys.modules["homeassistant.util"] = ha_util
    sys.modules["homeassistant.util.dt"] = ha_dt

    # homeassistant.helpers.*
    ha_helpers = types.ModuleType("homeassistant.helpers")
    sys.modules["homeassistant.helpers"] = ha_helpers

    ha_dr = types.ModuleType("homeassistant.helpers.device_registry")

    class DeviceEntryType(StrEnum):
        SERVICE = "service"

    class DeviceInfo(dict):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)

    ha_dr.DeviceEntryType = DeviceEntryType
    ha_dr.DeviceInfo = DeviceInfo
    sys.modules["homeassistant.helpers.device_registry"] = ha_dr

    ha_net = types.ModuleType("homeassistant.helpers.network")

    class NoURLAvailableError(Exception):
        pass

    def get_url(hass: Any, prefer_external: bool = False, allow_ip: bool = True) -> str:
        return getattr(hass, "_test_base_url", "http://192.168.1.50:8123")

    ha_net.NoURLAvailableError = NoURLAvailableError
    ha_net.get_url = get_url
    sys.modules["homeassistant.helpers.network"] = ha_net

    ha_sel = types.ModuleType("homeassistant.helpers.selector")

    class _StubSelector:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.args = args
            self.kwargs = kwargs

        def __call__(self, value: Any) -> Any:
            return value

    for cls_name in (
        "EntitySelector",
        "TextSelector",
        "NumberSelector",
        "SelectSelector",
        "BooleanSelector",
    ):
        setattr(ha_sel, cls_name, _StubSelector)

    for cfg_name in (
        "EntitySelectorConfig",
        "TextSelectorConfig",
        "NumberSelectorConfig",
        "SelectSelectorConfig",
        "SelectOptionDict",
    ):
        setattr(ha_sel, cfg_name, lambda *a, **kw: {"args": a, "kwargs": kw})

    class NumberSelectorMode(StrEnum):
        SLIDER = "slider"

    class SelectSelectorMode(StrEnum):
        DROPDOWN = "dropdown"

    ha_sel.NumberSelectorMode = NumberSelectorMode
    ha_sel.SelectSelectorMode = SelectSelectorMode
    sys.modules["homeassistant.helpers.selector"] = ha_sel

    ha_cv = types.ModuleType("homeassistant.helpers.config_validation")
    ha_cv.string = str
    ha_cv.boolean = bool
    ha_cv.entity_ids = list
    ha_cv.config_entry_only_config_schema = lambda domain: (lambda cfg: cfg)
    sys.modules["homeassistant.helpers.config_validation"] = ha_cv

    ha_typing = types.ModuleType("homeassistant.helpers.typing")
    ha_typing.ConfigType = dict
    sys.modules["homeassistant.helpers.typing"] = ha_typing

    ha_ep = types.ModuleType("homeassistant.helpers.entity_platform")
    ha_ep.AddEntitiesCallback = Any
    sys.modules["homeassistant.helpers.entity_platform"] = ha_ep

    # homeassistant.components.*
    ha_comp = types.ModuleType("homeassistant.components")
    sys.modules["homeassistant.components"] = ha_comp

    ha_http = types.ModuleType("homeassistant.components.http")

    class HomeAssistantView:
        @staticmethod
        def json(data: Any, status_code: int = 200) -> dict[str, Any]:
            return {"status": status_code, "data": data}

        @staticmethod
        def json_message(message: str, status_code: int = 400) -> dict[str, Any]:
            return {"status": status_code, "message": message}

    @dataclass
    class StaticPathConfig:
        url_path: str
        path: str
        cache_headers: bool = True

    ha_http.HomeAssistantView = HomeAssistantView
    ha_http.StaticPathConfig = StaticPathConfig
    sys.modules["homeassistant.components.http"] = ha_http

    ha_fe = types.ModuleType("homeassistant.components.frontend")
    ha_fe.add_extra_js_url = lambda hass, url: None
    ha_fe.remove_extra_js_url = lambda hass, url: None
    sys.modules["homeassistant.components.frontend"] = ha_fe

    ha_ws = types.ModuleType("homeassistant.components.websocket_api")
    ha_ws.websocket_command = lambda schema: (lambda fn: fn)
    ha_ws.async_response = lambda fn: fn
    ha_ws.async_register_command = lambda hass, fn: None
    ha_ws.ActiveConnection = Any
    sys.modules["homeassistant.components.websocket_api"] = ha_ws

    ha_pn = types.ModuleType("homeassistant.components.persistent_notification")
    ha_pn.created = []

    def async_create(hass: Any, message: str, title: str = "", notification_id: str = "") -> None:
        if hasattr(hass, "persistent_notifications"):
            hass.persistent_notifications.append(
                {"title": title, "message": message, "id": notification_id}
            )

    ha_pn.async_create = async_create
    sys.modules["homeassistant.components.persistent_notification"] = ha_pn

    ha_tts = types.ModuleType("homeassistant.components.tts")

    def generate_media_source_id(
        hass: Any,
        message: str,
        engine: str | None = None,
        language: str | None = None,
        options: dict | None = None,
        cache: bool | None = None,
    ) -> str:
        eng = engine or "tts.piper"
        return f"media-source://tts/{eng}?message={message}"

    ha_tts.generate_media_source_id = generate_media_source_id
    ha_tts.async_get_media_source_audio = None
    ha_comp.persistent_notification = ha_pn
    ha_comp.tts = ha_tts
    ha_comp.websocket_api = ha_ws
    sys.modules["homeassistant.components.tts"] = ha_tts


_install_ha_stubs_if_needed()
