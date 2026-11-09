# coding=utf-8
from .constants import MessageKind
from .errors import ProtocolError
from .target import Target
from .wire import string_types

HEADER_KEY = "__allurix__"
BATCH_KEY = "__allurix_batch__"


class Envelope(object):
    def __init__(self, kind, message_id, name, target, payload, error=None):
        # type: (str, str, str, Target, dict, dict) -> None
        self.kind = kind
        self.message_id = message_id
        self.name = name
        self.target = target
        self.payload = payload
        self.error = error

    def to_wire(self):
        # type: () -> dict
        value = {
            HEADER_KEY: {"kind": self.kind, "id": self.message_id, "name": self.name, "target": self.target.to_wire()},
            "payload": self.payload,
        }
        if self.error is not None:
            value["error"] = self.error
        return value

    @staticmethod
    def from_wire(value):
        # type: (dict) -> Envelope
        if not isinstance(value, dict):
            raise ProtocolError("envelope must be a dictionary")
        header = value.get(HEADER_KEY)
        if not isinstance(header, dict) or set(header) != set(("kind", "id", "name", "target")):
            raise ProtocolError("invalid envelope header")
        kind = header["kind"]
        if kind not in MessageKind.ALL:
            raise ProtocolError("invalid message kind")
        for field in ("id", "name"):
            if not isinstance(header[field], string_types) or not header[field]:
                raise ProtocolError("invalid envelope %s" % field)
        if not isinstance(value.get("payload"), dict):
            raise ProtocolError("envelope payload must be a dictionary")
        expected = (HEADER_KEY, "payload", "error") if kind == MessageKind.RPC_ERROR else (HEADER_KEY, "payload")
        if set(value) != set(expected):
            raise ProtocolError("invalid envelope fields")
        if kind == MessageKind.RPC_ERROR and not isinstance(value.get("error"), dict):
            raise ProtocolError("RPC error body is missing")
        return Envelope(
            kind, header["id"], header["name"], Target.from_wire(header["target"]), value["payload"], value.get("error")
        )
