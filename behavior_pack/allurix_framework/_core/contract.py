# coding=utf-8
import math

from .constants import Node
from .errors import ProtocolError
from .wire import WireModel, string_types


class RpcContract(object):
    name = None
    request = None
    response = None
    sources = Node.ALL
    timeout = 5.0


class MessageContract(object):
    name = None
    payload = None
    sources = Node.ALL


class EventContract(object):
    name = None
    payload = None
    sources = Node.ALL


class ContractSpec(object):
    def __init__(
        self, contract, kind, name, sources, request_type=None, response_type=None, payload_type=None, timeout=None
    ):
        # type: (type, str, str, tuple, type, type, type, float) -> None
        self.contract = contract
        self.kind = kind
        self.name = name
        self.sources = tuple(sources)
        self.request_type = request_type
        self.response_type = response_type
        self.payload_type = payload_type
        self.timeout = timeout

    def allows(self, node_type):
        # type: (str) -> bool
        return node_type in self.sources


def _validate_name(contract):
    # type: (type) -> str
    name = getattr(contract, "name", None)
    if not isinstance(name, string_types) or not name:
        raise ProtocolError("contract name must be non-empty text")
    return name


def _validate_sources(contract):
    # type: (type) -> tuple
    sources = tuple(getattr(contract, "sources", Node.ALL))
    if not sources or any(source not in Node.ALL for source in sources):
        raise ProtocolError("contract sources are invalid")
    return sources


def _validate_model(model, field_name):
    # type: (type, str) -> type
    if not isinstance(model, type) or not issubclass(model, WireModel):
        raise ProtocolError("%s must be a WireModel class" % field_name)
    return model


def get_contract_spec(contract):
    # type: (type) -> ContractSpec
    if not isinstance(contract, type):
        raise ProtocolError("contract must be a class")
    name = _validate_name(contract)
    sources = _validate_sources(contract)

    if issubclass(contract, RpcContract):
        request_type = _validate_model(getattr(contract, "request", None), "request")
        response_type = _validate_model(getattr(contract, "response", None), "response")
        timeout = float(getattr(contract, "timeout", 5.0))
        if timeout <= 0 or math.isnan(timeout) or math.isinf(timeout):
            raise ProtocolError("contract timeout must be finite and positive")
        return ContractSpec(
            contract, "rpc", name, sources, request_type=request_type, response_type=response_type, timeout=timeout
        )

    if issubclass(contract, MessageContract):
        return ContractSpec(
            contract,
            "message",
            name,
            sources,
            payload_type=_validate_model(getattr(contract, "payload", None), "payload"),
        )

    if issubclass(contract, EventContract):
        return ContractSpec(
            contract,
            "event",
            name,
            sources,
            payload_type=_validate_model(getattr(contract, "payload", None), "payload"),
        )

    raise ProtocolError("unknown contract type")


class ContractCatalog(object):
    def __init__(self):
        # type: () -> None
        self._by_name = {}

    def register(self, contract):
        # type: (type) -> ContractSpec
        spec = get_contract_spec(contract)
        existing = self._by_name.get(spec.name)
        if existing is not None and existing.contract is not contract:
            raise ProtocolError("duplicate contract name: %s" % spec.name)
        self._by_name[spec.name] = spec
        return spec

    def get(self, name):
        # type: (str) -> ContractSpec
        return self._by_name.get(name)
