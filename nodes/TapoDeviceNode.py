import udi_interface

from tapo_cloud import TapoCloudClient

LOGGER = udi_interface.LOGGER


class TapoDeviceNode(udi_interface.Node):
    """
    Represents a single Tapo device pulled from the TP-Link cloud account.

    At this stage the node only reflects the cloud-reported online/offline
    status and basic identity information. Local IP based control will be
    added once the device has been discovered on the LAN.
    """

    id = 'tapodevice'
    drivers = [{'driver': 'ST', 'value': 0, 'uom': 2}]
    commands = {}

    def __init__(self, polyglot, primary, address, name, device):
        super(TapoDeviceNode, self).__init__(polyglot, primary, address, name)
        self.poly = polyglot
        self.device = device
        self.poly.subscribe(self.poly.START, self.start, address)

    def start(self):
        self.setDriver('ST', 1 if self.device.get('status') == 1 else 0)
        LOGGER.info(
            "Tapo device '%s' model=%s type=%s deviceId=%s status=%s",
            TapoCloudClient.decode_alias(self.device.get('alias')),
            self.device.get('deviceModel'),
            self.device.get('deviceType'),
            self.device.get('deviceId'),
            self.device.get('status'),
        )

    def query(self, command=None):
        self.reportDrivers()
