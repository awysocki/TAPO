#!/usr/bin/env python
"""
Tapo NodeServer for Polyglot v3 (PG3).

Logs in to the TP-Link/Tapo cloud account, pulls the device list and
creates ISY nodes for the lights, plugs and switches found.
"""
import sys

import udi_interface

LOGGER = udi_interface.LOGGER

from nodes import TapoController

if __name__ == "__main__":
    try:
        polyglot = udi_interface.Interface([TapoController])
        polyglot.start()

        control = TapoController(polyglot, 'controller', 'controller', 'TapoNodeServer')

        polyglot.runForever()
    except (KeyboardInterrupt, SystemExit):
        LOGGER.warning("Received interrupt or exit...")
        polyglot.stop()
    except Exception as err:
        LOGGER.error('Exception: {0}'.format(err), exc_info=True)
    sys.exit(0)
