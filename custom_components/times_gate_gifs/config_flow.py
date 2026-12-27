"""Config flow for Times Gate GIFs. There is nothing to ask."""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

DOMAIN = "times_gate_gifs"


class TimesGateGifsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Confirm, then create the entry."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="Times Gate GIFs", data={})
        return self.async_show_form(step_id="user")
