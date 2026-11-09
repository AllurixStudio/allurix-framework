# coding=utf-8
from .. import config
from .._core.constants import Node, WIRE_DATA_KEY
from .._core.errors import TransportError
from .._core.transport import Transport


class ServerTransport(Transport):
    def __init__(self, system):
        # type: (object) -> None
        Transport.__init__(self, system, Node.SERVER)

    def _start_listeners(self):
        # type: () -> None
        self._listen(config.MOD_NAMESPACE, config.CLIENT_SYSTEM_NAME, config.CLIENT_NOTIFY_EVENT, self._from_client)

    def _from_client(self, args):
        # type: (dict) -> None
        self._deliver(args, Node.CLIENT)

    def send(self, target, encoded):
        # type: (Target, str) -> None
        data = {WIRE_DATA_KEY: encoded}
        if target.kind == "client":
            self.system.NotifyToClient(target.player_id, config.SERVER_NOTIFY_EVENT, data)
        elif target.kind == "clients":
            self.system.NotifyToMultiClients(list(target.player_ids), config.SERVER_NOTIFY_EVENT, data)
        elif target.kind == "all_clients":
            self.system.BroadcastToAllClient(config.SERVER_NOTIFY_EVENT, data)
        else:
            raise TransportError("Server Notify requires a Client target")
