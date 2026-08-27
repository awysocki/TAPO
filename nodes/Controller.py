import hashlib

import udi_interface

from nodes import TapoDeviceNode
from tapo_cloud import TapoCloudClient, TapoCloudError
from tapo_local import discover_local_devices, normalize_mac

LOGGER = udi_interface.LOGGER
Custom = udi_interface.Custom


class TapoController(udi_interface.Node):
    """
    Controller node. Handles the Tapo cloud login/credentials and
    discovery of devices (lights, plugs, switches) registered to the
    account.
    """

    id = 'controller'
    drivers = [{'driver': 'ST', 'value': 1, 'uom': 2}]

    # Field definitions shown to the user in the "Custom Configuration
    # Parameters" section of the dashboard. These are pushed to Polyglot
    # on start() so the fields exist up front instead of the user having
    # to add them manually.
    TYPED_PARAMS = [
        {
            'name': 'tapo_username',
            'title': 'Tapo/TP-Link Cloud Username (email)',
            'isRequired': True,
        },
        {
            'name': 'tapo_password',
            'title': 'Tapo/TP-Link Cloud Password',
            'isRequired': True,
        },
        {
            'name': 'local_username',
            'title': 'Local device owner Username (optional, only if devices are shared from another account)',
            'isRequired': False,
        },
        {
            'name': 'local_password',
            'title': 'Local device owner Password (optional, only if devices are shared from another account)',
            'isRequired': False,
        },
        {
            'name': 'device_ip_overrides',
            'title': 'Manual Device IP Overrides (use if LAN discovery misses a device)',
            'isList': True,
            'params': [
                {
                    'name': 'mac',
                    'title': 'Device MAC Address (see logs, with or without colons)',
                    'isRequired': True,
                },
                {
                    'name': 'ip',
                    'title': 'Local IP Address',
                    'isRequired': True,
                },
            ],
        },
    ]

    def __init__(self, polyglot, primary, address, name):
        super(TapoController, self).__init__(polyglot, primary, address, name)
        self.poly = polyglot
        self.name = 'TAPO Devices'
        self.username = None
        self.password = None
        self.local_username = None
        self.local_password = None
        self.device_ip_overrides = {}
        self._discovered = False

        self.Notices = Custom(polyglot, 'notices')
        self.TypedParameters = Custom(polyglot, 'customtypedparams')
        self.TypedData = Custom(polyglot, 'customtypeddata')
        # Persists node address -> last known local IP across restarts.
        self.LocalHosts = Custom(polyglot, 'customdata')

        self.poly.subscribe(self.poly.START, self.start, address)
        self.poly.subscribe(self.poly.CUSTOMTYPEDPARAMS, self.typedParameterHandler)
        self.poly.subscribe(self.poly.CUSTOMTYPEDDATA, self.typedDataHandler)
        self.poly.subscribe(self.poly.CUSTOMDATA, self.customDataHandler)
        self.poly.subscribe(self.poly.POLL, self.poll)

        self.poly.ready()
        self.poly.addNode(self, rename=True)

    def start(self):
        self.poly.updateProfile()
        self.poly.setCustomParamsDoc()
        # Define the input fields up front so they show up in the
        # dashboard even before the user has entered anything.
        self.TypedParameters.load(self.TYPED_PARAMS, True)
        self.setDriver('ST', 1)
        self.check_params()
        if self.username and self.password and not self._discovered:
            self._discovered = True
            self.discover()

    def typedParameterHandler(self, params):
        self.TypedParameters.load(params)

    def typedDataHandler(self, params):
        self.TypedData.load(params)
        had_creds = bool(self.username and self.password)
        self.check_params()
        if not had_creds and self.username and self.password and not self._discovered:
            self._discovered = True
            self.discover()

    def customDataHandler(self, data):
        self.LocalHosts.load(data)

    def poll(self, flag):
        if 'longPoll' in flag:
            LOGGER.debug('longPoll (controller)')
        else:
            LOGGER.debug('shortPoll (controller)')

    def check_params(self):
        self.Notices.clear()

        self.username = self.TypedData.tapo_username
        self.password = self.TypedData.tapo_password
        # Newer Tapo/Kasa devices derive their local encryption key from
        # the account that *owns* the device. If these devices are only
        # shared to the cloud account above, local auth needs the actual
        # owner's credentials instead.
        self.local_username = self.TypedData.local_username or self.username
        self.local_password = self.TypedData.local_password or self.password

        overrides = self.TypedData.device_ip_overrides or []
        self.device_ip_overrides = {
            normalize_mac(o.get('mac')): o.get('ip')
            for o in overrides if o.get('mac') and o.get('ip')
        }

        if not self.username or not self.password:
            self.Notices['auth'] = (
                'Please set your Tapo/TP-Link Cloud Username and Password in '
                'the configuration page.'
            )

    def discover(self, *args, **kwargs):
        if not self.username or not self.password:
            LOGGER.error('discover: missing tapo_username/tapo_password, cannot log in')
            return

        client = TapoCloudClient(self.username, self.password, logger=LOGGER)
        try:
            client.login()
            devices = client.get_device_list()
        except TapoCloudError as e:
            LOGGER.error('discover: Tapo cloud login/list failed: %s', e)
            self.Notices['cloud_error'] = 'Tapo cloud error: {}'.format(e)
            return
        except Exception as e:
            LOGGER.error('discover: unexpected error talking to Tapo cloud: %s', e, exc_info=True)
            self.Notices['cloud_error'] = 'Unexpected error contacting Tapo cloud: {}'.format(e)
            return

        self.Notices.delete('cloud_error')
        LOGGER.info('discover: found %d device(s) on the Tapo account', len(devices))
        for device in devices:
            LOGGER.info(
                "discover: seen alias='%s' deviceType=%s model=%s status=%s role=%s",
                TapoCloudClient.decode_alias(device.get('alias')), device.get('deviceType'),
                device.get('deviceModel'), device.get('status'), device.get('role'),
            )
            LOGGER.debug('discover: raw device data: %s', device)

        supported = [d for d in devices if TapoCloudClient.is_supported_device(d)]
        LOGGER.info('discover: %d device(s) are lights/plugs/switches', len(supported))

        local_macs = {}
        target = self._broadcast_target()
        try:
            local_macs = discover_local_devices(self.local_username, self.local_password, timeout=8, target=target)
            LOGGER.info(
                "discover: found %d device(s) on the local network (broadcast target=%s)",
                len(local_macs), target,
            )
        except Exception as e:
            LOGGER.error('discover: local network discovery failed: %s', e, exc_info=True)

        for device in supported:
            address = self._address_for(device)
            name = TapoCloudClient.decode_alias(device.get('alias')) or device.get('deviceModel') or address

            mac = normalize_mac(device.get('deviceMac'))
            host = self.device_ip_overrides.get(mac) or local_macs.get(mac) or self.LocalHosts.get(address)
            if host:
                self.LocalHosts[address] = host
            else:
                LOGGER.warning("discover: no local IP found yet for '%s' (mac=%s)", name, mac)

            node = TapoDeviceNode(
                self.poly, self.address, address, name, device,
                host=host, username=self.local_username, password=self.local_password,
            )
            self.poly.addNode(node, rename=True)

        if not supported:
            self.Notices['no_devices'] = (
                'Logged in to Tapo cloud but found no light/plug/switch '
                'devices on this account.'
            )
        else:
            self.Notices.delete('no_devices')

    def _broadcast_target(self):
        """
        The generic 255.255.255.255 broadcast doesn't always reach devices
        from PG3's network context, so use the subnet broadcast address
        Polyglot already reports for its interface (e.g. 192.168.3.255).
        """
        net_info = getattr(self.poly, 'network_interface', None)
        if isinstance(net_info, dict) and net_info.get('broadcast'):
            return net_info['broadcast']
        getter = getattr(self.poly, 'getNetworkInterface', None)
        if getter:
            try:
                net_info = getter()
                if isinstance(net_info, dict):
                    return net_info.get('broadcast')
            except Exception as e:
                LOGGER.debug('_broadcast_target: getNetworkInterface failed: %s', e)
        return None

    @staticmethod
    def _address_for(device):
        """ISY node addresses must be <= 14 characters, lowercase alnum."""
        device_id = device.get('deviceId', '')
        digest = hashlib.sha1(device_id.encode('utf-8')).hexdigest()
        return 'd' + digest[:13]

    def query(self, command=None):
        nodes = self.poly.getNodes()
        for node in nodes:
            nodes[node].reportDrivers()

    def delete(self):
        LOGGER.info('Tapo node server being deleted')

    def stop(self):
        LOGGER.debug('Tapo NodeServer stopped.')

    commands = {
        'QUERY': query,
        'DISCOVER': discover,
    }
