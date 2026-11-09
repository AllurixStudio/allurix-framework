# coding=utf-8
import mod.server.extraServerApi as serverApi

from .._core import Node, Runtime
from .modules import create_catalog
from .transport import ServerTransport

ServerSystem = serverApi.GetServerSystemCls()


class FrameworkServerSystem(ServerSystem):
    def __init__(self, namespace, system_name):
        # type: (str, str) -> None
        ServerSystem.__init__(self, namespace, system_name)
        self.transport = ServerTransport(self)
        self.runtime = Runtime(Node.SERVER, self.transport, create_catalog())
        self.runtime.start()

    def Update(self):
        # type: () -> object
        self.runtime.update()
        return ServerSystem.Update(self)

    def Destroy(self):
        # type: () -> None
        try:
            self.runtime.shutdown()
        finally:
            ServerSystem.Destroy(self)
