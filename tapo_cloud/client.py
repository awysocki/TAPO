"""
Minimal TP-Link / Tapo cloud API client.

This talks to the same "cloud" API that the Tapo mobile app uses to log in
and retrieve the list of devices registered to an account. It is only used
to discover devices (name, model, id, online status). Actual control of a
device happens over the local network directly with the device's IP, which
is handled elsewhere.
"""
import uuid
import requests

CLOUD_URL = "https://wap.tplinkcloud.com"

# Device "deviceType" prefixes that we care about for this node server.
# Cameras, hubs, routers, etc. are ignored.
SUPPORTED_DEVICE_TYPES = (
    "SMART.TAPOPLUG",
    "SMART.TAPOBULB",
    "SMART.TAPOSWITCH",
    "SMART.TAPOSTRIP",
)


class TapoCloudError(Exception):
    """Raised when the TP-Link cloud API returns an error."""


class TapoCloudClient:
    """Simple client for the TP-Link/Tapo cloud login + device list API."""

    def __init__(self, username, password, logger=None):
        self.username = username
        self.password = password
        self.logger = logger
        self.token = None
        # A stable id for this "app install". Any UUID works.
        self.terminal_uuid = str(uuid.uuid4())

    def _log(self, msg):
        if self.logger:
            self.logger.debug(msg)

    def _post(self, method, params, use_token=False, timeout=10):
        url = CLOUD_URL
        if use_token:
            if not self.token:
                raise TapoCloudError("Not logged in, no token available")
            url = "{}?token={}".format(CLOUD_URL, self.token)

        payload = {"method": method, "params": params}
        self._log("POST {} method={}".format(url, method))
        response = requests.post(url, json=payload, timeout=timeout)
        response.raise_for_status()
        data = response.json()

        error_code = data.get("error_code", -1)
        if error_code != 0:
            raise TapoCloudError(
                "Tapo cloud call '{}' failed (error_code={}): {}".format(
                    method, error_code, data.get("msg", "unknown error")
                )
            )
        return data.get("result", {})

    def login(self):
        """Log in to the TP-Link cloud and store the session token."""
        result = self._post(
            "login",
            {
                "appType": "Tapo_Ios",
                "cloudUserName": self.username,
                "cloudPassword": self.password,
                "terminalUUID": self.terminal_uuid,
            },
        )
        self.token = result.get("token")
        if not self.token:
            raise TapoCloudError("Login succeeded but no token was returned")
        return self.token

    def get_device_list(self):
        """Return the raw list of devices registered to the account."""
        if not self.token:
            self.login()
        result = self._post("getDeviceList", {}, use_token=True)
        return result.get("deviceList", [])

    @staticmethod
    def is_supported_device(device):
        """
        Best-effort filter for lights / plugs / switches.

        The cloud API does not expose whether a device is Matter-enabled,
        so for now we only filter by device type. Matter capability will
        need to be confirmed later via the device's local API.
        """
        device_type = (device.get("deviceType") or "").upper()
        return any(device_type.startswith(t) for t in SUPPORTED_DEVICE_TYPES)
