"""Config flow for the PF OpenWrt integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .const import (
    CONF_DEVICES,
    CONF_HOST,
    CONF_NAME,
    CONF_PORT,
    CONF_TOKEN,
    DEFAULT_PORT,
    DOMAIN,
)
from .installer import InstallError, async_install_agent

_LOGGER = logging.getLogger(__name__)

TITLE = "PF OpenWrt"
CONF_SSH_USERNAME = "ssh_username"
CONF_PASSWORD = "password"
CONF_SSH_PORT = "ssh_port"


def _device_schema(defaults: dict | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
            vol.Required(
                CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)
            ): int,
            vol.Optional(CONF_TOKEN, default=defaults.get(CONF_TOKEN, "")): str,
            vol.Optional(CONF_NAME, default=defaults.get(CONF_NAME, "")): str,
        }
    )


def _install_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_HOST): str,
            vol.Required(CONF_SSH_USERNAME, default="root"): str,
            vol.Required(CONF_PASSWORD): str,
            vol.Optional(CONF_SSH_PORT, default=22): int,
            vol.Optional(CONF_PORT, default=DEFAULT_PORT): int,
            vol.Optional(CONF_TOKEN, default=""): str,
            vol.Optional(CONF_NAME, default=""): str,
        }
    )


def _clean(device: dict[str, Any]) -> dict[str, Any]:
    """Normalise a device dict, dropping empty optional fields."""
    out = {CONF_HOST: device[CONF_HOST], CONF_PORT: int(device[CONF_PORT])}
    if device.get(CONF_TOKEN):
        out[CONF_TOKEN] = device[CONF_TOKEN]
    if device.get(CONF_NAME):
        out[CONF_NAME] = device[CONF_NAME]
    return out


class PFOpenWrtConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for PF OpenWrt."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise discovery state."""
        self._discovered: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PFOpenWrtOptionsFlow:
        """Return the options flow."""
        return PFOpenWrtOptionsFlow()

    @callback
    def _single_entry(self) -> ConfigEntry | None:
        entries = self.hass.config_entries.async_entries(DOMAIN)
        return entries[0] if entries else None

    def _devices_of(self, entry: ConfigEntry) -> list[dict]:
        return list(
            entry.options.get(CONF_DEVICES) or entry.data.get(CONF_DEVICES) or []
        )

    async def _add_to_existing(
        self, entry: ConfigEntry, device: dict
    ) -> ConfigFlowResult:
        devices = self._devices_of(entry)
        if any(d.get(CONF_HOST) == device[CONF_HOST] for d in devices):
            return self.async_abort(reason="already_configured")
        devices.append(_clean(device))
        self.hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_DEVICES: devices}
        )
        return self.async_abort(reason="device_added")

    async def _create_or_add(self, device: dict) -> ConfigFlowResult:
        """Create the single entry, or add the device to an existing one."""
        entry = self._single_entry()
        if entry is not None:
            return await self._add_to_existing(entry, device)
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=TITLE, data={CONF_DEVICES: [_clean(device)]}
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user connect to a running agent or install one over SSH."""
        return self.async_show_menu(
            step_id="user", menu_options=["connect", "install"]
        )

    async def async_step_connect(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Connect to a device already running the agent."""
        if user_input is not None:
            return await self._create_or_add(user_input)
        return self.async_show_form(step_id="connect", data_schema=_device_schema())

    async def async_step_install(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Install the agent over SSH using the device's root password."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                result = await async_install_agent(
                    user_input[CONF_HOST],
                    user_input[CONF_SSH_USERNAME],
                    user_input[CONF_PASSWORD],
                    ssh_port=user_input.get(CONF_SSH_PORT, 22),
                    port=user_input.get(CONF_PORT, DEFAULT_PORT),
                    token=user_input.get(CONF_TOKEN) or None,
                )
            except InstallError as err:
                _LOGGER.warning("Agent install failed: %s", err)
                errors["base"] = "install_failed"
            else:
                return await self._create_or_add(
                    {
                        CONF_HOST: user_input[CONF_HOST],
                        CONF_PORT: result["port"],
                        CONF_TOKEN: result["token"],
                        CONF_NAME: user_input.get(CONF_NAME, ""),
                    }
                )
        return self.async_show_form(
            step_id="install", data_schema=_install_schema(), errors=errors
        )

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle an OpenWrt agent discovered over mDNS."""
        props = discovery_info.properties or {}
        name = props.get("name") or discovery_info.hostname.removesuffix(".local.")
        self._discovered = {
            CONF_HOST: discovery_info.host,
            CONF_PORT: discovery_info.port or DEFAULT_PORT,
            CONF_NAME: name,
        }
        entry = self._single_entry()
        if entry is not None and any(
            d.get(CONF_HOST) == discovery_info.host for d in self._devices_of(entry)
        ):
            return self.async_abort(reason="already_configured")
        self.context["title_placeholders"] = {"name": name}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm a discovered device and collect its token."""
        if user_input is not None:
            device = {**self._discovered, CONF_TOKEN: user_input.get(CONF_TOKEN, "")}
            entry = self._single_entry()
            if entry is not None:
                return await self._add_to_existing(entry, device)
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=TITLE, data={CONF_DEVICES: [_clean(device)]}
            )
        return self.async_show_form(
            step_id="zeroconf_confirm",
            data_schema=vol.Schema(
                {vol.Optional(CONF_TOKEN, default=""): str}
            ),
            description_placeholders={
                "name": self._discovered.get(CONF_NAME, ""),
                "host": self._discovered.get(CONF_HOST, ""),
            },
        )


class PFOpenWrtOptionsFlow(OptionsFlow):
    """Options flow to add or remove OpenWrt devices."""

    def _devices(self) -> list[dict]:
        entry = self.config_entry
        return list(
            entry.options.get(CONF_DEVICES) or entry.data.get(CONF_DEVICES) or []
        )

    def __init__(self) -> None:
        """Initialise the options flow."""
        self._edit_host: str | None = None

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the add/edit/remove menu."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["add_device", "edit_device", "remove_device"],
        )

    async def async_step_add_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a device to the managed list."""
        if user_input is not None:
            devices = self._devices()
            devices.append(_clean(user_input))
            return self.async_create_entry(data={CONF_DEVICES: devices})
        return self.async_show_form(
            step_id="add_device", data_schema=_device_schema()
        )

    async def async_step_edit_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a device to edit (e.g. to update its token)."""
        devices = self._devices()
        if not devices:
            return self.async_abort(reason="no_devices")
        if user_input is not None:
            self._edit_host = user_input[CONF_HOST]
            return await self.async_step_edit_device_values()
        options = {
            d[CONF_HOST]: f"{d.get(CONF_NAME) or d[CONF_HOST]} ({d[CONF_HOST]})"
            for d in devices
        }
        return self.async_show_form(
            step_id="edit_device",
            data_schema=vol.Schema({vol.Required(CONF_HOST): vol.In(options)}),
        )

    async def async_step_edit_device_values(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the selected device's host, port, token and name."""
        devices = self._devices()
        current = next(
            (d for d in devices if d[CONF_HOST] == self._edit_host), None
        )
        if current is None:
            return self.async_abort(reason="no_devices")
        if user_input is not None:
            new_list = [
                _clean(user_input) if d[CONF_HOST] == self._edit_host else d
                for d in devices
            ]
            return self.async_create_entry(data={CONF_DEVICES: new_list})
        return self.async_show_form(
            step_id="edit_device_values", data_schema=_device_schema(current)
        )

    async def async_step_remove_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove one or more devices from the managed list."""
        devices = self._devices()
        if user_input is not None:
            keep = [
                d
                for d in devices
                if d[CONF_HOST] not in user_input.get("hosts", [])
            ]
            return self.async_create_entry(data={CONF_DEVICES: keep})
        if not devices:
            return self.async_abort(reason="no_devices")
        options = {
            d[CONF_HOST]: f"{d.get(CONF_NAME) or d[CONF_HOST]} ({d[CONF_HOST]})"
            for d in devices
        }
        return self.async_show_form(
            step_id="remove_device",
            data_schema=vol.Schema(
                {vol.Required("hosts", default=[]): cv.multi_select(options)}
            ),
        )
