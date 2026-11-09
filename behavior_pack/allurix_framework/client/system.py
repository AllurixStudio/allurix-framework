# coding=utf-8
import mod.client.extraClientApi as clientApi

from .._core import Node, Runtime
from .modules import create_catalog
from .transport import ClientTransport

ClientSystem = clientApi.GetClientSystemCls()


class FrameworkClientSystem(ClientSystem):
    def __init__(self, namespace, system_name):
        # type: (str, str) -> None
        ClientSystem.__init__(self, namespace, system_name)
        self.transport = ClientTransport(self, clientApi.GetLocalPlayerId())
        self.runtime = Runtime(Node.CLIENT, self.transport, create_catalog())
        self.runtime.start()

    def Update(self):
        # type: () -> object
        self.runtime.update()
        return ClientSystem.Update(self)

    def Destroy(self):
        # type: () -> None
        try:
            self.runtime.shutdown()
        finally:
            ClientSystem.Destroy(self)
