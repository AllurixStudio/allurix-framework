# coding=utf-8
import time
import traceback
from uuid import uuid4

from .constants import MessageKind, Node
from .contract import get_contract_spec
from .engine_events import EngineEventFacade
from .envelope import BATCH_KEY, Envelope
from .errors import (
    AuthorizationError,
    FrameworkError,
    InternalError,
    ProtocolError,
    TimeoutError,
    TransportError,
    ValidationError,
    error_from_wire,
)
from .logger import logger
from .module import ModuleContext, ModuleManager
from .registry import HandlerRegistry
from .request import RequestHandle, RequestManager
from .router import CallContext, Caller, EventFacade, MessageFacade, RpcFacade, validate_target
from .target import Target
from .timers import ModuleTimers, TimerScheduler
from .wire import CanonicalCodec, WireModel


class RuntimeContext(ModuleContext):
    def __init__(self, manager, module_id, runtime):
        # type: (ModuleManager, str, Runtime) -> None
        ModuleContext.__init__(self, manager, module_id)
        self.rpc = RpcFacade(runtime, module_id)
        self.message = MessageFacade(runtime, module_id)
        self.events = EventFacade(runtime, module_id)
        self.engine_events = EngineEventFacade(getattr(runtime.transport, "system", None))
        self.timers = ModuleTimers(runtime.timers)
        self.logger = logger
        self.node = runtime.node_type


class Runtime(object):
    def __init__(self, node_type, transport, module_catalog, codec=None, clock=None, enabled_modules=None):
        # type: (str, Transport, ModuleCatalog, CanonicalCodec, Callable[[], float], tuple[str, ...]) -> None
        if node_type not in Node.ALL or transport.node_type != node_type:
            raise ProtocolError("runtime and transport nodes must match")
        self.node_type = node_type
        self.transport = transport
        self.codec = codec or CanonicalCodec()
        self.clock = clock or time.time
        self.timers = TimerScheduler(clock=self.clock)
        self.requests = RequestManager(clock=self.clock)
        self.handlers = HandlerRegistry()
        self.modules = ModuleManager(
            module_catalog,
            self.handlers,
            enabled=enabled_modules,
            context_factory=self._make_context,
            request_manager=self.requests,
        )
        self._queued_messages = {}  # type: dict[tuple, list]
        self.started = False
        self._starting = False
        self._accepting_work = False

    def _make_context(self, manager, module_id):
        # type: (ModuleManager, str) -> RuntimeContext
        return RuntimeContext(manager, module_id, self)

    def start(self):
        # type: () -> None
        if self.started:
            return
        self._starting = True
        self._accepting_work = True
        try:
            self.transport.start(self.receive)
            self.modules.start()
        except Exception:
            self._accepting_work = False
            self.timers.clear()
            self.requests.fail_all()
            self._queued_messages = {}
            self.transport.stop()
            raise
        finally:
            self._starting = False
        self.started = True
        logger.ready(self.node_type)

    def shutdown(self):
        # type: () -> None
        if not self.started:
            return
        self._accepting_work = False
        errors = []
        for cleanup in (
            self.modules.stop,
            self._flush_queued_messages,
            self.timers.clear,
            self.requests.fail_all,
            self.transport.stop,
        ):
            try:
                cleanup()
            except Exception as error:
                errors.append(error)
                logger.error(self.node_type, "shutdown failed: %s" % error)
        self._queued_messages = {}
        self.started = False
        if errors:
            raise errors[0]

    def update(self, now=None):
        # type: (float) -> tuple[int, int]
        if not self.started:
            return 0, 0
        now = self.clock() if now is None else now
        expired = self.requests.expire(now)
        replaced = self.modules.refresh()
        self.timers.tick(now)
        self.modules.update(now)
        self._flush_queued_messages()
        return expired, replaced

    @staticmethod
    def _target_key(target):
        # type: (Target) -> tuple
        return target.kind, target.player_id, target.player_ids

    def _send_envelopes(self, target, envelopes):
        # type: (Target, list[Envelope]) -> None
        # Split full batches before exceeding wire limits; a single envelope must already fit.
        group = []
        encoded = None
        for envelope in envelopes:
            candidate = group + [envelope.to_wire()]
            value = candidate[0] if len(candidate) == 1 else {BATCH_KEY: candidate}
            try:
                candidate_encoded = self.codec.dumps(value)
            except ValidationError:
                if not group:
                    raise
                self.transport.send(target, encoded)
                group = [envelope.to_wire()]
                encoded = self.codec.dumps(group[0])
            else:
                group = candidate
                encoded = candidate_encoded
        if group:
            self.transport.send(target, encoded)

    def _flush_queued_target(self, target):
        # type: (Target) -> None
        group = self._queued_messages.pop(self._target_key(target), None)
        if group is not None:
            self._send_envelopes(group[0], group[1])

    def _flush_queued_messages(self):
        # type: () -> None
        groups, self._queued_messages = self._queued_messages, {}
        for target, envelopes in groups.values():
            try:
                self._send_envelopes(target, envelopes)
            except Exception as error:
                logger.error(self.node_type, "queued message flush failed: %s" % error)

    def _send_envelope(self, target, envelope):
        # type: (Target, Envelope) -> None
        if target.kind == "local":
            self._dispatch(envelope, self._local_metadata())
            return
        self._flush_queued_target(target)
        self._send_envelopes(target, [envelope])

    def _validate_outbound(self, target, spec, kind):
        # type: (Target, ContractSpec, str) -> None
        if not self._accepting_work:
            raise TransportError("runtime is not accepting work")
        validate_target(self.node_type, target, kind)
        if not spec.allows(self.node_type):
            raise AuthorizationError("contract source is not allowed")

    def request(self, owner, target, contract, payload, timeout=None):
        # type: (str, Target, type, WireModel, float) -> RequestHandle
        spec = get_contract_spec(contract)
        self._validate_outbound(target, spec, MessageKind.RPC_REQUEST)
        handle = self.requests.create(owner, timeout=spec.timeout if timeout is None else timeout)
        handle.contract = contract
        handle.target = Target.from_wire(target.to_wire())
        try:
            envelope = Envelope(
                MessageKind.RPC_REQUEST, handle.request_id, spec.name, handle.target, payload.to_wire(self.codec.limits)
            )
            self._send_envelope(handle.target, envelope)
        except Exception as error:
            self.requests.fail(
                handle.request_id, error if isinstance(error, FrameworkError) else TransportError(str(error))
            )
        return handle

    def send_one_way(self, target, contract, payload, kind, queue=False):
        # type: (Target, type, WireModel, str, bool) -> bool
        spec = get_contract_spec(contract)
        self._validate_outbound(target, spec, kind)
        target = Target.from_wire(target.to_wire())
        envelope = Envelope(kind, uuid4().hex, spec.name, target, payload.to_wire(self.codec.limits))
        if queue and target.kind != "local":
            self.codec.dumps(envelope.to_wire())
            key = self._target_key(target)
            self._queued_messages.setdefault(key, [target, []])[1].append(envelope)
        else:
            self._send_envelope(target, envelope)
        return True

    def _local_metadata(self):
        # type: () -> dict
        return {"source_node": self.node_type, "player_id": getattr(self.transport, "player_id", None)}

    def receive(self, encoded, metadata):
        # type: (str, dict) -> None
        if not self._accepting_work:
            return
        expected_source = Node.CLIENT if self.node_type == Node.SERVER else Node.SERVER
        if metadata.get("source_node") != expected_source:
            raise AuthorizationError("invalid physical source")
        if expected_source == Node.CLIENT:
            Target.client(metadata.get("player_id"))
        value = self.codec.loads(encoded)
        if isinstance(value, dict) and BATCH_KEY in value:
            batch = value[BATCH_KEY]
            if set(value) != set((BATCH_KEY,)) or not isinstance(batch, list) or not batch:
                raise ProtocolError("invalid message batch")
            envelopes = [Envelope.from_wire(item) for item in batch]
        else:
            envelopes = [Envelope.from_wire(value)]
        for envelope in envelopes:
            self._validate_inbound_target(envelope.target)
            self._dispatch(envelope, metadata)

    def _validate_inbound_target(self, target):
        # type: (Target) -> None
        if self.node_type == Node.SERVER and target.kind == "server":
            return
        if self.node_type == Node.CLIENT:
            player_id = self.transport.player_id
            if target.kind == "all_clients":
                return
            if target.kind == "client" and target.player_id == player_id:
                return
            if target.kind == "clients" and player_id in target.player_ids:
                return
        raise AuthorizationError("network target does not belong to this endpoint")

    def _dispatch(self, envelope, metadata):
        # type: (Envelope, dict) -> None
        if envelope.kind in (MessageKind.RPC_RESPONSE, MessageKind.RPC_ERROR):
            self._receive_response(envelope, metadata)
        else:
            self._receive_request(envelope, metadata)

    def _receive_response(self, envelope, metadata):
        # type: (Envelope, dict) -> None
        handle = self.requests.get(envelope.message_id)
        if handle is None:
            return
        spec = get_contract_spec(handle.contract)
        target = handle.target
        expected_source = {"local": self.node_type, "server": Node.SERVER, "client": Node.CLIENT}.get(target.kind)
        if envelope.name != spec.name or metadata.get("source_node") != expected_source:
            raise AuthorizationError("RPC response does not match its request")
        if target.kind == "client" and metadata.get("player_id") != target.player_id:
            raise AuthorizationError("RPC response came from another player")
        if self.clock() >= handle.deadline:
            self.requests.fail(handle.request_id, TimeoutError("request timed out"))
            return
        if envelope.kind == MessageKind.RPC_ERROR:
            self.requests.fail(handle.request_id, error_from_wire(envelope.error))
            return
        try:
            result = spec.response_type.from_wire(envelope.payload)
        except FrameworkError as error:
            self.requests.fail(handle.request_id, error)
            return
        self.requests.succeed(handle.request_id, result)

    def _receive_request(self, envelope, metadata):
        # type: (Envelope, dict) -> None
        if not self._starting:
            self.modules.refresh()
        kind = {MessageKind.RPC_REQUEST: "rpc", MessageKind.MESSAGE: "message", MessageKind.EVENT: "event"}.get(
            envelope.kind
        )
        spec = self.handlers.get_spec(kind, envelope.name)
        try:
            if spec is None:
                raise ProtocolError("handler not found: %s" % envelope.name)
            if not spec.allows(metadata["source_node"]):
                raise AuthorizationError("contract source is not allowed")
            model = spec.request_type if kind == "rpc" else spec.payload_type
            payload = model.from_wire(envelope.payload)
            call = CallContext(
                metadata["source_node"], Caller(metadata.get("player_id")), envelope.message_id, envelope.name
            )
            result = self.handlers.invoke(kind, envelope.name, call, payload)
            if kind == "rpc":
                if not isinstance(result, spec.response_type):
                    raise ProtocolError("handler response must be %s" % spec.response_type.__name__)
                self._reply(envelope, metadata, result.to_wire(self.codec.limits))
        except Exception as error:
            if envelope.kind != MessageKind.RPC_REQUEST:
                raise
            if not isinstance(error, FrameworkError):
                logger.error(self.node_type, traceback.format_exc())
                error = InternalError("internal handler error")
            self._reply(envelope, metadata, {}, error)

    def _reply(self, request, metadata, payload, error=None):
        # type: (Envelope, dict, dict, FrameworkError) -> None
        if request.target.kind == "local":
            target = Target.local()
        elif self.node_type == Node.SERVER:
            target = Target.client(metadata["player_id"])
        else:
            target = Target.server()
        response = Envelope(
            MessageKind.RPC_ERROR if error is not None else MessageKind.RPC_RESPONSE,
            request.message_id,
            request.name,
            target,
            payload,
            error.to_wire() if error is not None else None,
        )
        self._send_envelope(target, response)
