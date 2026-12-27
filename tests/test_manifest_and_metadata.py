"""Validation tests for HACS, Marketplace, and Hassfest metadata consistency."""

from __future__ import annotations

import json
from pathlib import Path
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
COMP_DIR = REPO_ROOT / "custom_components" / "sonos_intercom"


def test_manifest_hassfest_key_ordering_and_fields() -> None:
    """Verify manifest.json has domain, name first, sorted keys, and required HACS fields."""
    manifest_text = (COMP_DIR / "manifest.json").read_text(encoding="utf-8")
    manifest = json.loads(manifest_text)
    keys = list(manifest.keys())

    assert keys[0] == "domain"
    assert keys[1] == "name"
    assert keys[2:] == sorted(keys[2:]), "Hassfest requires alphabetical keys after domain and name"

    assert manifest["domain"] == "sonos_intercom"
    for required in ("codeowners", "documentation", "issue_tracker", "version"):
        assert manifest.get(required), f"Missing required manifest field: {required}"


def test_hacs_json_and_brand_icons_present() -> None:
    """Verify hacs.json and PNG brand icons exist with valid PNG headers."""
    hacs_data = json.loads((REPO_ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert hacs_data["name"] == "Sonos Intercom"

    for icon_name in ("icon.png", "icon@2x.png"):
        icon_path = COMP_DIR / "brand" / icon_name
        assert icon_path.is_file(), f"Missing {icon_path}"
        header = icon_path.read_bytes()[:8]
        assert header == b"\x89PNG\r\n\x1a\n"


def test_services_yaml_matches_translations_en_json() -> None:
    """Verify every action and field in services.yaml has translations in en.json."""
    services = yaml.safe_load((COMP_DIR / "services.yaml").read_text(encoding="utf-8"))
    translations = json.loads(
        (COMP_DIR / "translations" / "en.json").read_text(encoding="utf-8")
    )

    assert "title" not in translations.get("config", {}), (
        "Hassfest forbids 'title' directly inside 'config'"
    )

    tr_services = translations["services"]
    assert set(services.keys()) == set(tr_services.keys())

    for svc_name, svc_def in services.items():
        tr_fields = tr_services[svc_name]["fields"]
        yaml_fields = svc_def.get("fields", {})
        assert set(yaml_fields.keys()) == set(tr_fields.keys()), (
            f"Field mismatch in service '{svc_name}'"
        )
