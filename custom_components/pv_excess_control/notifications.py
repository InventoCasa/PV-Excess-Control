"""Notification manager for PV Excess Control."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

import logging
import re

from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations

from .const import DEFAULT_NOTIFICATION_SETTINGS, DOMAIN, NotificationEvent

_LOGGER = logging.getLogger(__name__)

# Translation category holding the notification texts
# (``"notifications"`` in strings.json / translations/*.json).
TRANSLATION_CATEGORY = "notifications"
_TRANSLATION_PREFIX = f"component.{DOMAIN}.{TRANSLATION_CATEGORY}."

# Built-in English texts. They are used when Home Assistant cannot provide a
# translation (unknown language, missing key, broken placeholder) and keep the
# English output identical to earlier releases.
DEFAULT_TEXTS: dict[str, str] = {
    "title": "PV Excess Control",
    "decimal_separator": ".",
    "appliance_on": "{name} started: {reason} ({power}W)",
    "appliance_off": "{name} stopped: {reason}",
    "override": "{name} override active",
    "override_until": "{name} override active until {until}",
    "force_charge_started": "Battery force charge started",
    "force_charge_stopped": "Battery force charge stopped",
    "grid_charge_started": "Battery grid charge started: {power}W",
    "grid_charge_stopped": "Battery grid charge stopped: {reason}",
    "sensor_unavailable": "{sensor} unavailable - control paused",
    "daily_summary": "Today: {ratio}% self-consumption, saved {savings}, {solar} kWh solar",
    "forecast_warning": "Tomorrow: low solar ({forecast} kWh). {actions}",
    "plan_deviation": "{name} deviated from plan: {details}",
}

_NUMBER_RE = re.compile(r"^-?\d+\.\d+$")


class NotificationManager:
    """Manages sending notifications for configurable events with rate limiting."""

    def __init__(
        self,
        hass: HomeAssistant,
        notification_settings: dict[str, bool] | None = None,
        notification_service: str | None = None,
    ) -> None:
        self.hass = hass
        self.settings = notification_settings if notification_settings is not None else DEFAULT_NOTIFICATION_SETTINGS.copy()
        self.service = notification_service  # e.g., "notify.mobile_app_phone"
        self._last_sent: dict[str, datetime] = {}
        self._rate_limit_seconds = 300  # 5 minutes

    # ------------------------------------------------------------------
    # Translations
    # ------------------------------------------------------------------

    async def _async_texts(self) -> dict[str, str]:
        """Return the notification texts for the configured HA language.

        Home Assistant merges English into every language, so a missing
        German key still yields the English text. Any failure falls back to
        the built-in English defaults.
        """
        try:
            language = self.hass.config.language or "en"
            translations = await async_get_translations(
                self.hass, language, TRANSLATION_CATEGORY, [DOMAIN],
            )
        except Exception:  # noqa: BLE001 - notifications must never fail on translations
            _LOGGER.debug("Notification translations unavailable, using English", exc_info=True)
            return {}
        if not isinstance(translations, Mapping):
            return {}
        return {
            key[len(_TRANSLATION_PREFIX):]: value
            for key, value in translations.items()
            if isinstance(key, str) and key.startswith(_TRANSLATION_PREFIX)
            and isinstance(value, str)
        }

    @staticmethod
    def _render(texts: Mapping[str, str], key: str, **params: object) -> str:
        """Render text ``key`` with ``params``; fall back to English on errors."""
        separator = texts.get("decimal_separator", ".")
        values = {
            name: (value.replace(".", separator)
                   if isinstance(value, str) and separator != "." and _NUMBER_RE.match(value)
                   else value)
            for name, value in params.items()
        }
        template = texts.get(key)
        if template is not None:
            try:
                return template.format(**values)
            except (KeyError, IndexError, ValueError):
                _LOGGER.debug("Invalid notification translation for %s: %r", key, template)
        return DEFAULT_TEXTS[key].format(**params)

    @staticmethod
    def _render_reason(
        texts: Mapping[str, str],
        reason: str,
        reason_key: str | None,
        reason_params: Mapping[str, str] | None,
    ) -> str:
        """Translate an optimizer reason when a key and translation exist."""
        if not reason_key:
            return reason
        template = texts.get(f"reasons.{reason_key}")
        if template is None:
            return reason
        separator = texts.get("decimal_separator", ".")
        values = {
            name: (value.replace(".", separator)
                   if separator != "." and _NUMBER_RE.match(value) else value)
            for name, value in (reason_params or {}).items()
        }
        try:
            return template.format(**values)
        except (KeyError, IndexError, ValueError):
            _LOGGER.debug("Invalid reason translation for %s: %r", reason_key, template)
            return reason

    def _should_send(self, event_type: str) -> bool:
        """Return True if the event is enabled and not rate-limited."""
        return bool(self.settings.get(event_type, False)) and not self._is_rate_limited(event_type)

    async def _async_notify_text(
        self,
        event_type: str,
        key: str,
        texts: Mapping[str, str] | None = None,
        **params: object,
    ) -> bool:
        """Render a translated message and title, then send it."""
        if not self._should_send(event_type):
            return False
        if texts is None:
            texts = await self._async_texts()
        return await self.async_notify(
            event_type,
            self._render(texts, key, **params),
            title=self._render(texts, "title"),
        )

    async def async_notify(
        self,
        event_type: str,
        message: str,
        title: str = "PV Excess Control",
    ) -> bool:
        """Send notification if event is enabled and not rate-limited."""
        if not self.settings.get(event_type, False):
            return False
        if self._is_rate_limited(event_type):
            return False

        # Set BEFORE the call to avoid TOCTOU race
        self._last_sent[event_type] = datetime.now()

        if self.service:
            if "." not in self.service:
                _LOGGER.warning("Invalid notification service format: %s (expected domain.service)", self.service)
                return False
            domain, service_name = self.service.split(".", 1)
            await self.hass.services.async_call(
                domain,
                service_name,
                {"message": message, "title": title},
            )
        else:
            await self.hass.services.async_call(
                "persistent_notification",
                "create",
                {
                    "message": message,
                    "title": title,
                    "notification_id": f"pv_excess_{event_type}",
                },
            )

        return True

    def _is_rate_limited(self, event_type: str) -> bool:
        """Return True if the event was sent within the rate limit window."""
        last = self._last_sent.get(event_type)
        if last is None:
            return False
        return (datetime.now() - last).total_seconds() < self._rate_limit_seconds

    # ------------------------------------------------------------------
    # Convenience methods for common notifications
    # ------------------------------------------------------------------

    async def notify_appliance_on(
        self,
        name: str,
        reason: str,
        power: float,
        reason_key: str | None = None,
        reason_params: Mapping[str, str] | None = None,
    ) -> bool:
        """Send notification that an appliance was turned on."""
        if not self._should_send(NotificationEvent.APPLIANCE_ON):
            return False
        texts = await self._async_texts()
        return await self._async_notify_text(
            NotificationEvent.APPLIANCE_ON, "appliance_on", texts,
            name=name,
            reason=self._render_reason(texts, reason, reason_key, reason_params),
            power=f"{power:.0f}",
        )

    async def notify_appliance_off(
        self,
        name: str,
        reason: str,
        reason_key: str | None = None,
        reason_params: Mapping[str, str] | None = None,
    ) -> bool:
        """Send notification that an appliance was turned off."""
        if not self._should_send(NotificationEvent.APPLIANCE_OFF):
            return False
        texts = await self._async_texts()
        return await self._async_notify_text(
            NotificationEvent.APPLIANCE_OFF, "appliance_off", texts,
            name=name,
            reason=self._render_reason(texts, reason, reason_key, reason_params),
        )

    async def notify_override(self, name: str, until: str | None = None) -> bool:
        """Send notification that a manual override was activated."""
        if until:
            return await self._async_notify_text(
                NotificationEvent.OVERRIDE_ACTIVATED, "override_until", name=name, until=until,
            )
        return await self._async_notify_text(
            NotificationEvent.OVERRIDE_ACTIVATED, "override", name=name,
        )

    async def notify_force_charge(self, active: bool) -> bool:
        """Send notification about battery force charge start/stop."""
        return await self._async_notify_text(
            NotificationEvent.FORCE_CHARGE,
            "force_charge_started" if active else "force_charge_stopped",
        )

    async def notify_battery_grid_charge_engaged(self, power_w: float) -> bool:
        """Send notification when the integration commands the inverter to grid-charge."""
        return await self._async_notify_text(
            NotificationEvent.FORCE_CHARGE, "grid_charge_started", power=f"{power_w:.0f}",
        )

    async def notify_battery_grid_charge_disengaged(self, reason: str) -> bool:
        """Send notification when the integration releases the inverter from grid-charge."""
        return await self._async_notify_text(
            NotificationEvent.FORCE_CHARGE, "grid_charge_stopped", reason=reason,
        )

    async def notify_sensor_unavailable(self, sensor_name: str) -> bool:
        """Send notification that a required sensor is unavailable."""
        return await self._async_notify_text(
            NotificationEvent.SENSOR_UNAVAILABLE, "sensor_unavailable", sensor=sensor_name,
        )

    async def notify_daily_summary(
        self, ratio: float, savings: float, solar_kwh: float
    ) -> bool:
        """Send daily summary notification."""
        return await self._async_notify_text(
            NotificationEvent.DAILY_SUMMARY, "daily_summary",
            ratio=f"{ratio:.0f}", savings=f"{savings:.2f}", solar=f"{solar_kwh:.1f}",
        )

    async def notify_forecast_warning(self, tomorrow_kwh: float, actions: str) -> bool:
        """Send notification warning about low solar forecast tomorrow."""
        return await self._async_notify_text(
            NotificationEvent.FORECAST_WARNING, "forecast_warning",
            forecast=f"{tomorrow_kwh:.1f}", actions=actions,
        )

    async def notify_plan_deviation(self, name: str, details: str) -> bool:
        """Send notification that an appliance deviated from its plan."""
        return await self._async_notify_text(
            NotificationEvent.PLAN_DEVIATION, "plan_deviation", name=name, details=details,
        )
