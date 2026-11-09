# coding=utf-8
from .._core import MessageContract, Node, RpcContract, WireModel
from .._core.schema import Text


class PingRequest(WireModel):
    fields = (("text", Text(max_length=128, strip=False)),)


class PingResponse(WireModel):
    fields = (("text", Text(max_length=128, strip=False)), ("player_id", Text(max_length=64, strip=False)))


class Ping(RpcContract):
    name = "allurix_framework.example.ping"
    request = PingRequest
    response = PingResponse
    sources = (Node.CLIENT,)
    timeout = 5.0


class NoticePayload(WireModel):
    fields = (("text", Text(max_length=256, strip=False)),)


class Notice(MessageContract):
    name = "allurix_framework.example.notice"
    payload = NoticePayload
    sources = (Node.SERVER,)
