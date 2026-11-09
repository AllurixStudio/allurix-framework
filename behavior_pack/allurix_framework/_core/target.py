# coding=utf-8
from .errors import ProtocolError
from .wire import string_types


class Target(object):
    def __init__(self, kind, player_id=None, player_ids=()):
        # type: (str, str, tuple[str, ...]) -> None
        self.kind = kind
        self.player_id = player_id
        self.player_ids = tuple(player_ids)

    @staticmethod
    def local():
        # type: () -> Target
        return Target("local")

    @staticmethod
    def server():
        # type: () -> Target
        return Target("server")

    @staticmethod
    def client(player_id):
        # type: (str) -> Target
        if not isinstance(player_id, string_types) or not player_id:
            raise ProtocolError("player id must be non-empty text")
        return Target("client", player_id=player_id)

    @staticmethod
    def clients(player_ids):
        # type: (list[str]) -> Target
        if not isinstance(player_ids, (list, tuple)) or not player_ids:
            raise ProtocolError("client target list cannot be empty")
        unique = []
        for player_id in player_ids:
            Target.client(player_id)
            if player_id not in unique:
                unique.append(player_id)
        return Target("clients", player_ids=tuple(unique))

    @staticmethod
    def all_clients():
        # type: () -> Target
        return Target("all_clients")

    def to_wire(self):
        # type: () -> dict
        value = {"kind": self.kind}
        if self.player_id is not None:
            value["player_id"] = self.player_id
        if self.player_ids:
            value["player_ids"] = list(self.player_ids)
        return value

    @staticmethod
    def from_wire(value):
        # type: (dict) -> Target
        if not isinstance(value, dict):
            raise ProtocolError("target must be a dictionary")
        kind = value.get("kind")
        fields = {
            "local": ("kind",),
            "server": ("kind",),
            "client": ("kind", "player_id"),
            "clients": ("kind", "player_ids"),
            "all_clients": ("kind",),
        }.get(kind)
        if fields is None or set(value) != set(fields):
            raise ProtocolError("invalid target fields")
        if kind == "client":
            return Target.client(value["player_id"])
        if kind == "clients":
            return Target.clients(value["player_ids"])
        return Target(kind)
