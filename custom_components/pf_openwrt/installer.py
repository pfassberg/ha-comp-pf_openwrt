"""Install the OpenWrt agent over SSH from the config flow.

This lets a user set everything up by entering the device's root password, as an
alternative to running the ``wget | sh`` one-liner on the device by hand. The
password is used only to open the SSH session and is never stored; only the
resulting agent token is kept.
"""

from __future__ import annotations

import logging
import shlex

import asyncssh

from .const import RAW_BASE

_LOGGER = logging.getLogger(__name__)


class InstallError(Exception):
    """Raised when the SSH install fails."""


async def async_install_agent(
    host: str,
    username: str,
    password: str,
    *,
    ssh_port: int = 22,
    port: int = 8919,
    token: str | None = None,
    raw_base: str = RAW_BASE,
) -> dict:
    """Install the agent on ``host`` over SSH and return {token, port}.

    Downloads and runs ``install.sh`` on the device with the chosen port and
    (optional) token, then reads the token the script reports back.
    """
    env = f"PF_PORT={int(port)}"
    if token:
        env += f" PF_TOKEN={shlex.quote(token)}"
    url = f"{raw_base}/install.sh"
    script = (
        f"wget -O /tmp/pf-install.sh {shlex.quote(url)} 2>/dev/null "
        f"|| curl -fsSL -o /tmp/pf-install.sh {shlex.quote(url)}; "
        f"{env} sh /tmp/pf-install.sh; rc=$?; rm -f /tmp/pf-install.sh; exit $rc"
    )

    try:
        async with asyncssh.connect(
            host,
            port=ssh_port,
            username=username,
            password=password,
            known_hosts=None,  # first-run on a trusted LAN; TOFU not available here
        ) as conn:
            result = await conn.run(f"sh -c {shlex.quote(script)}", check=False)
    except (OSError, asyncssh.Error) as err:
        raise InstallError(f"ssh: {err}") from err

    output = f"{result.stdout}{result.stderr}"
    if result.exit_status not in (0, None):
        _LOGGER.debug("Agent install on %s failed (%s):\n%s", host, result.exit_status, output)
        raise InstallError(output.strip()[-400:] or f"exit {result.exit_status}")

    found = token
    for line in output.splitlines():
        if "token:" in line:
            found = line.split("token:", 1)[1].strip()
    return {"token": found or "", "port": int(port)}
