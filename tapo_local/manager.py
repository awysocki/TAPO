"""
Local network (LAN) control of Tapo/Kasa devices using python-kasa.

The TP-Link cloud only tells us which devices exist and their MAC address -
it does not expose local IPs. This module broadcasts a local discovery
request and matches responses back to cloud devices by MAC address, then
provides simple sync wrappers to query/control a device by IP.
"""
import asyncio

from kasa import Discover


def normalize_mac(mac):
    """Normalize a MAC address for comparison (strip separators, uppercase)."""
    if not mac:
        return ''
    return mac.upper().replace(':', '').replace('-', '')


def discover_local_devices(username, password, timeout=8, target=None):
    """
    Broadcast-discover devices on the local network.

    Returns a dict of {normalized_mac: host}. Newer Tapo devices require
    the TP-Link cloud username/password to authenticate; older Kasa
    devices ignore them. The local KLAP handshake is case-sensitive on
    the email even though the cloud login is not, so it's normalized to
    lowercase here.
    """
    async def _run():
        kwargs = {'discovery_timeout': timeout}
        if target:
            kwargs['target'] = target
        if username and password:
            kwargs['username'] = username.strip().lower()
            kwargs['password'] = password

        found = await Discover.discover(**kwargs)
        result = {}
        for host, dev in found.items():
            try:
                if not getattr(dev, 'mac', None):
                    await dev.update()
                mac = normalize_mac(getattr(dev, 'mac', None))
                if mac:
                    result[mac] = host
            except Exception:
                # One misbehaving/unauthenticated device shouldn't block the rest.
                pass
            finally:
                disconnect = getattr(dev, 'disconnect', None)
                if disconnect:
                    try:
                        await disconnect()
                    except Exception:
                        pass
        return result

    return asyncio.run(_run())


def connect_device(host, username=None, password=None):
    """Connect to a single device by host/IP and return the Device object."""
    async def _run():
        kwargs = {}
        if username and password:
            kwargs['username'] = username.strip().lower()
            kwargs['password'] = password
        dev = await Discover.discover_single(host, **kwargs)
        await dev.update()
        return dev

    return asyncio.run(_run())


def refresh_device(device):
    """Re-query a connected Device object for its current state."""
    asyncio.run(device.update())


def turn_on(device):
    async def _run():
        await device.turn_on()
        await device.update()

    asyncio.run(_run())


def turn_off(device):
    async def _run():
        await device.turn_off()
        await device.update()

    asyncio.run(_run())
