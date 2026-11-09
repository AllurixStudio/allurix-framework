# coding=utf-8
from mod.common.mod import Mod
import mod.client.extraClientApi as clientApi
import mod.server.extraServerApi as serverApi

from . import config


@Mod.Binding(name=config.MOD_NAMESPACE, version=config.MOD_VERSION)
class AllurixFrameworkMod(object):
    @Mod.InitServer()
    def init_server(self):
        # type: () -> None
        serverApi.RegisterSystem(config.MOD_NAMESPACE, config.SERVER_SYSTEM_NAME, config.SERVER_SYSTEM_PATH)

    @Mod.InitClient()
    def init_client(self):
        # type: () -> None
        clientApi.RegisterSystem(config.MOD_NAMESPACE, config.CLIENT_SYSTEM_NAME, config.CLIENT_SYSTEM_PATH)
