import udi_interface

from tapo_cloud import TapoCloudClient
from tapo_local import connect_device, refresh_device, turn_on, turn_off

LOGGER = udi_interface.LOGGER


class TapoDeviceNode(udi_interface.Node):
    """
    Represents a single Tapo device pulled from the TP-Link cloud account.

    If a local IP was found for the device (via LAN discovery matched by
    MAC address), this node talks to it directly over the LAN to get live
    status and to turn it on/off. Otherwise it falls back to the last
    known cloud-reported status.
    """

    id = 'tapodevice'
    drivers = [{'driver': 'ST', 'value': 0, 'uom': 2}]

    def __init__(self, polyglot, primary, address, name, device, host=None, username=None, password=None):
        super(TapoDeviceNode, self).__init__(polyglot, primary, address, name)
        self.poly = polyglot
        self.device = device
        self.host = host
        self.username = username
        self.password = password
        self._local = None

        self.poly.subscribe(self.poly.START, self.start, address)
        self.poly.subscribe(self.poly.POLL, self.poll)

    def start(self):
        LOGGER.info(
            "Tapo device '%s' model=%s type=%s deviceId=%s host=%s",
            TapoCloudClient.decode_alias(self.device.get('alias')),
            self.device.get('deviceModel'),
            self.device.get('deviceType'),
            self.device.get('deviceId'),
            self.host,
        )
        self._connect_local()
        self._refresh_status()

    def _connect_local(self):
        if self._local is not None or not self.host:
            return
        try:
            self._local = connect_device(self.host, self.username, self.password)
            LOGGER.info("%s: connected locally at %s", self.name, self.host)
        except Exception as e:
            LOGGER.error("%s: local connect to %s failed: %s", self.name, self.host, e)
            self._local = None

    def _refresh_status(self):
        if not self._local:
            self._connect_local()
        if self._local:
            try:
                refresh_device(self._local)
                self.setDriver('ST', 1 if self._local.is_on else 0)
                return
            except Exception as e:
                LOGGER.error("%s: local status refresh failed: %s", self.name, e)
                self._local = None

        # Fall back to the last known cloud-reported status.
        self.setDriver('ST', 1 if self.device.get('status') == 1 else 0)

    def poll(self, polltype):
        if 'shortPoll' in polltype:
            self._refresh_status()

    def cmd_on(self, command=None):
        self._connect_local()
        if not self._local:
            LOGGER.error("%s: cannot turn on, no local connection to %s", self.name, self.host)
            return
        try:
            turn_on(self._local)
            self.setDriver('ST', 1)
        except Exception as e:
            LOGGER.error("%s: turn_on failed: %s", self.name, e)

    def cmd_off(self, command=None):
        self._connect_local()
        if not self._local:
            LOGGER.error("%s: cannot turn off, no local connection to %s", self.name, self.host)
            return
        try:
            turn_off(self._local)
            self.setDriver('ST', 0)
        except Exception as e:
            LOGGER.error("%s: turn_off failed: %s", self.name, e)

    def query(self, command=None):
        self._refresh_status()
        self.reportDrivers()

    commands = {
        'DON': cmd_on,
        'DOF': cmd_off,
        'QUERY': query,
    }
