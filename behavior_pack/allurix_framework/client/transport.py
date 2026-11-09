# coding=utf-8
from .. import config
from .._core.constants import Node, WIRE_DATA_KEY
from .._core.errors import TransportError
from .._core.transport import Transport


class ClientTransport(Transport):
    def __init__(self, system, player_id):
        # type: (object, str) -> None
        Transport.__init__(self, system, Node.CLIENT, player_id=player_id)

    def _start_listeners(self):
        # type: () -> None
        self._listen(config.MOD_NAMESPACE, config.SERVER_SYSTEM_NAME, config.SERVER_NOTIFY_EVENT, self._from_server)

    def _from_server(self, args):
        # type: (dict) -> None
        self._deliver(args, Node.SERVER)

    def send(self, target, encoded):
        # type: (Target, str) -> None
        if target.kind != "server":
            raise TransportError("Client can only Notify the Server")
        self.system.NotifyToServer(config.CLIENT_NOTIFY_EVENT, {WIRE_DATA_KEY: encoded})
