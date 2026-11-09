# coding=utf-8
from .constants import MessageKind, Node
from .contract import get_contract_spec
from .errors import ProtocolError
from .request import RequestHandle
from .target import Target
from .wire import WireModel


class Caller(object):
    def __init__(self, player_id=None):
        # type: (str) -> None
        self.player_id = player_id


class CallContext(object):
    def __init__(self, source_node, caller, request_id, contract_name):
        # type: (str, Caller, str, str) -> None
        self.source_node = source_node
        self.caller = caller
        self.request_id = request_id
        self.contract_name = contract_name


def validate_target(source_node, target, kind):
    # type: (str, Target, str) -> None
    if not isinstance(target, Target):
        raise ProtocolError("target must be a Target")
    Target.from_wire(target.to_wire())
    allowed = {Node.CLIENT: ("local", "server"), Node.SERVER: ("local", "client", "clients", "all_clients")}
    if target.kind not in allowed.get(source_node, ()):
        raise ProtocolError("%s cannot target %s" % (source_node, target.kind))
    if target.kind in ("clients", "all_clients") and kind == MessageKind.RPC_REQUEST:
        raise ProtocolError("multi-client RPC is not supported")


def validate_payload_type(model, expected_type):
    # type: (WireModel, type) -> None
    if not isinstance(model, expected_type):
        raise ProtocolError("payload must be %s" % expected_type.__name__)


class RpcFacade(object):
    def __init__(self, runtime, owner):
        # type: (Runtime, str) -> None
        self.runtime = runtime
        self.owner = owner

    def request(self, target, contract, payload, timeout=None):
        # type: (Target, type, WireModel, float) -> RequestHandle
        spec = get_contract_spec(contract)
        if spec.kind != "rpc":
            raise ProtocolError("RPC request requires an RpcContract")
        validate_payload_type(payload, spec.request_type)
        return self.runtime.request(self.owner, target, contract, payload, timeout)


class MessageFacade(object):
    def __init__(self, runtime, owner):
        # type: (Runtime, str) -> None
        self.runtime = runtime
        self.owner = owner

    def send(self, target, contract, payload, queue=False):
        # type: (Target, type, WireModel, bool) -> bool
        spec = get_contract_spec(contract)
        if spec.kind != "message":
            raise ProtocolError("message send requires a MessageContract")
        validate_payload_type(payload, spec.payload_type)
        return self.runtime.send_one_way(target, contract, payload, MessageKind.MESSAGE, queue=queue)


class EventFacade(object):
    def __init__(self, runtime, owner):
        # type: (Runtime, str) -> None
        self.runtime = runtime
        self.owner = owner

    def publish(self, target, contract, payload):
        # type: (Target, type, WireModel) -> bool
        spec = get_contract_spec(contract)
        if spec.kind != "event":
            raise ProtocolError("event publish requires an EventContract")
        validate_payload_type(payload, spec.payload_type)
        if target.kind == "local" and self.runtime.handlers.get_spec("event", spec.name) is None:
            self.runtime._validate_outbound(target, spec, MessageKind.EVENT)
            payload.to_wire(self.runtime.codec.limits)
            return True
        return self.runtime.send_one_way(target, contract, payload, MessageKind.EVENT)
