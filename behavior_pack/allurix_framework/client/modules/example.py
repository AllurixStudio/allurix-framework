# coding=utf-8
from ..._core import Module, Target, message, module
from ..._protocol.example import Notice, Ping, PingRequest


@module("allurix_framework.example.client")
class ClientExampleModule(Module):
    def __init__(self):
        # type: () -> None
        Module.__init__(self)
        self.last_notice = None  # type: unicode

    def ping(self, text):
        # type: (str) -> RequestHandle
        return self.ctx.rpc.request(Target.server(), Ping, PingRequest(text))

    @message.handler(Notice)
    def _on_notice(self, call, payload):
        # type: (CallContext, NoticePayload) -> None
        self.last_notice = payload.text
