"""Runtime translations for user-facing texts (notifications, status sensor).

Texts live in the ``notifications`` block of strings.json /
translations/<lang>.json and are loaded through Home Assistant's
translation helper in the configured HA language. Home Assistant merges
English into every language, so a missing key falls back to English.

Rendering helpers are pure functions so they can be used from sync code
(sensor properties) once the texts are cached.
"""
from __future__ import annotations

from collections.abc import Mapping
import logging
import re

from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

TRANSLATION_CATEGORY = "notifications"
_TRANSLATION_PREFIX = f"component.{DOMAIN}.{TRANSLATION_CATEGORY}."
_CACHE_KEY = "_i18n_texts"
_NUMBER_RE = re.compile(r"^[-+]?\d+\.\d+$")


async def async_load_texts(hass: HomeAssistant) -> dict[str, str]:
    """Load (and cache) the texts for the configured HA language.

    Returns an empty dict on any failure; callers then use English.
    """
    try:
        language = hass.config.language or "en"
        translations = await async_get_translations(
            hass, language, TRANSLATION_CATEGORY, [DOMAIN],
        )
    except Exception:  # noqa: BLE001 - texts must never break the integration
        _LOGGER.debug("Translations unavailable, using English", exc_info=True)
        return {}
    if not isinstance(translations, Mapping):
        return {}
    texts = {
        key[len(_TRANSLATION_PREFIX):]: value
        for key, value in translations.items()
        if isinstance(key, str) and key.startswith(_TRANSLATION_PREFIX)
        and isinstance(value, str)
    }
    try:
        domain_data = hass.data.setdefault(DOMAIN, {})
        if isinstance(domain_data, dict):
            domain_data[_CACHE_KEY] = texts
    except Exception:  # noqa: BLE001
        pass
    return texts


def cached_texts(hass: HomeAssistant | None) -> dict[str, str]:
    """Return the texts cached by ``async_load_texts`` (empty if none)."""
    try:
        domain_data = hass.data.get(DOMAIN) if hass is not None else None
    except Exception:  # noqa: BLE001
        return {}
    if isinstance(domain_data, dict):
        texts = domain_data.get(_CACHE_KEY)
        if isinstance(texts, dict):
            return texts
    return {}


def localize_params(texts: Mapping[str, str], params: Mapping[str, object]) -> dict[str, object]:
    """Apply the language's decimal separator to decimal-number parameters."""
    separator = texts.get("decimal_separator", ".")
    if separator == ".":
        return dict(params)
    return {
        name: (value.replace(".", separator)
               if isinstance(value, str) and _NUMBER_RE.match(value) else value)
        for name, value in params.items()
    }


def render(texts: Mapping[str, str], key: str, default: str, **params: object) -> str:
    """Render ``key`` with ``params``; fall back to ``default`` (English)."""
    template = texts.get(key)
    if template is not None:
        try:
            return template.format(**localize_params(texts, params))
        except (KeyError, IndexError, ValueError):
            _LOGGER.debug("Invalid translation for %s: %r", key, template)
    return default.format(**params)


def render_reason(
    texts: Mapping[str, str],
    reason: str,
    reason_key: str | None,
    reason_params: Mapping[str, str] | None,
) -> str:
    """Translate an optimizer reason when a key and a translation exist."""
    if not reason_key or not texts:
        return reason
    template = texts.get(f"reasons.{reason_key}")
    if template is None:
        return reason
    try:
        return template.format(**localize_params(texts, reason_params or {}))
    except (KeyError, IndexError, ValueError):
        _LOGGER.debug("Invalid reason translation for %s: %r", reason_key, template)
        return reason
