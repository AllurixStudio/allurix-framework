# coding=utf-8
from ..._core import Module, Target, module, rpc
from ..._protocol.example import Notice, NoticePayload, Ping, PingResponse


@module("allurix_framework.example.server")
class ServerExampleModule(Module):
    @rpc.handler(Ping)
    def _on_ping(self, call, payload):
        # type: (CallContext, PingRequest) -> PingResponse
        return PingResponse(payload.text, call.caller.player_id)

    def notify(self, player_id, text, queue=False):
        # type: (str, str, bool) -> bool
        return self.ctx.message.send(Target.client(player_id), Notice, NoticePayload(text), queue=queue)
