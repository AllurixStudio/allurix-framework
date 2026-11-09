# coding=utf-8
import importlib
import json
import sys
import types
import unittest

from allurix_framework import config
from allurix_framework.client.modules import create_catalog as client_catalog
from allurix_framework.client.modules.example import ClientExampleModule
from allurix_framework.client.transport import ClientTransport
from allurix_framework._core import (
    AuthorizationError,
    BusinessError,
    EventContract,
    Module,
    ModuleCatalog,
    Node,
    ProtocolError,
    RpcContract,
    Runtime,
    Target,
    TimeoutError,
    TransportError,
    ValidationError,
    WireLimits,
    WireModel,
    events,
    message,
    module,
    rpc,
)
from allurix_framework._core.constants import MessageKind, WIRE_DATA_KEY
from allurix_framework._core.envelope import BATCH_KEY, HEADER_KEY, Envelope
from allurix_framework._core.schema import Integer, List, Text
from allurix_framework._core.wire import CanonicalCodec, Model
from allurix_framework._protocol.example import Notice, NoticePayload, Ping, PingRequest, PingResponse
from allurix_framework.server.modules import create_catalog as server_catalog
from allurix_framework.server.modules.example import ServerExampleModule
from allurix_framework.server.transport import ServerTransport


class Network(object):
    def __init__(self):
        self.server = None
        self.clients = {}
        self.pending = []
        self.sent = []

    def send(self, sender, targets, event, data):
        self.sent.append((sender, targets, event, dict(data)))
        source = config.CLIENT_SYSTEM_NAME if sender.side == Node.CLIENT else config.SERVER_SYSTEM_NAME
        for target in targets:
            if target is not None:
                self.pending.append((target, source, event, dict(data)))

    def pump(self):
        count = 0
        while self.pending:
            target, source, event, data = self.pending.pop(0)
            target.emit(config.MOD_NAMESPACE, source, event, data)
            count += 1
            if count > 1000:
                raise AssertionError("unexpected Notify loop")


class FakeSystem(object):
    def __init__(self, network, side, player_id=None):
        self.network = network
        self.side = side
        self.player_id = player_id
        self.listeners = []
        self.destroyed = False
        self.updates = 0
        if side == Node.SERVER:
            network.server = self
        else:
            network.clients[player_id] = self

    def ListenForEvent(self, *listener):
        self.listeners.append(listener)

    def UnListenForEvent(self, *listener):
        self.listeners.remove(listener)

    def emit(self, namespace, system_name, event, data):
        for ns, name, key, _, callback in list(self.listeners):
            if (ns, name, key) == (namespace, system_name, event):
                callback(dict(data))

    def NotifyToServer(self, event, data):
        data = dict(data)
        data["__id__"] = self.player_id
        self.network.send(self, [self.network.server], event, data)

    def NotifyToClient(self, player_id, event, data):
        self.network.send(self, [self.network.clients.get(player_id)], event, data)

    def NotifyToMultiClients(self, player_ids, event, data):
        self.network.send(self, [self.network.clients.get(value) for value in player_ids], event, data)

    def BroadcastToAllClient(self, event, data):
        self.network.send(self, list(self.network.clients.values()), event, data)

    def Update(self):
        self.updates += 1

    def Destroy(self):
        self.destroyed = True


@module("test.client")
class ClientProbe(Module):
    def __init__(self):
        Module.__init__(self)
        self.received = []

    @message.handler(Notice)
    def notice(self, call, payload):
        self.received.append(payload.text)

    def ping(self, text):
        return self.ctx.rpc.request(Target.server(), Ping, PingRequest(text))


class ReversePing(RpcContract):
    name = "allurix_framework.test.reverse"
    request = PingRequest
    response = PingResponse
    sources = (Node.SERVER,)


@module("test.reverse")
class ReverseClient(Module):
    @rpc.handler(ReversePing)
    def reverse(self, call, payload):
        return PingResponse(payload.text, "reply")


class LocalEvent(EventContract):
    name = "allurix_framework.test.local"
    payload = NoticePayload
    sources = (Node.SERVER,)


class FrameworkTests(unittest.TestCase):
    def setUp(self):
        self.now = [1000.0]
        self.network = Network()
        self.server_system = FakeSystem(self.network, Node.SERVER)
        self.client_system = FakeSystem(self.network, Node.CLIENT, "-one")
        self.other_system = FakeSystem(self.network, Node.CLIENT, "-two")
        self.server = Runtime(
            Node.SERVER, ServerTransport(self.server_system), ModuleCatalog((ServerExampleModule,)), clock=self.clock
        )
        self.client = Runtime(
            Node.CLIENT,
            ClientTransport(self.client_system, "-one"),
            ModuleCatalog((ClientProbe, ReverseClient)),
            clock=self.clock,
        )
        self.other = Runtime(
            Node.CLIENT, ClientTransport(self.other_system, "-two"), ModuleCatalog((ClientProbe,)), clock=self.clock
        )
        self.runtimes = [self.server, self.client, self.other]
        for runtime in self.runtimes:
            runtime.start()
        self.probe = self.client.modules.instance("test.client")
        self.server_module = self.server.modules.instance("allurix_framework.example.server")

    def clock(self):
        return self.now[0]

    def tearDown(self):
        for runtime in reversed(self.runtimes):
            runtime.shutdown()

    def test_rpc_round_trip_uses_engine_identity_and_unicode(self):
        values = []
        handle = self.probe.ping("hello \u4f60\u597d".decode("unicode_escape")).then(values.append)
        self.assertTrue(handle.is_pending)
        self.network.pump()
        self.assertEqual(values[0].player_id, "-one")
        self.assertEqual(values[0].text, "hello \u4f60\u597d".decode("unicode_escape"))
        self.assertEqual(self.client.requests.pending_count, 0)
        late = []
        handle.then(late.append)
        self.assertEqual(late, values)

    def test_message_targets_and_broadcast(self):
        ctx = self.server_module.ctx
        for target, text in (
            (Target.client("-one"), "single"),
            (Target.clients(["-one", "-two"]), "multi"),
            (Target.all_clients(), "all"),
        ):
            ctx.message.send(target, Notice, NoticePayload(text))
        self.network.pump()
        self.assertEqual(self.probe.received, ["single", "multi", "all"])
        self.assertEqual(self.other.modules.instance("test.client").received, ["multi", "all"])

    def test_batching_flushes_before_immediate_message(self):
        self.server_module.notify("-one", "first", queue=True)
        self.server_module.notify("-one", "second", queue=True)
        self.assertEqual(len(self.network.sent), 0)
        self.server_module.notify("-one", "third")
        self.assertEqual(len(self.network.sent), 2)
        self.assertIn(BATCH_KEY, json.loads(self.network.sent[0][3][WIRE_DATA_KEY]))
        self.network.pump()
        self.assertEqual(self.probe.received, ["first", "second", "third"])

    def test_queued_snapshots_are_copied_and_oversized_batches_split(self):
        self.server.codec = CanonicalCodec(WireLimits(max_bytes=700))
        payload = NoticePayload("a" * 220)
        self.server_module.ctx.message.send(Target.client("-one"), Notice, payload, queue=True)
        payload.text = "changed"
        for value in ("b" * 220, "c" * 220):
            self.server_module.notify("-one", value, queue=True)
        self.server.update()
        self.assertGreater(len(self.network.sent), 1)
        self.assertTrue(all(len(item[3][WIRE_DATA_KEY]) <= 700 for item in self.network.sent))
        self.network.pump()
        self.assertEqual(self.probe.received, ["a" * 220, "b" * 220, "c" * 220])

    def test_timeout_duplicate_and_late_responses(self):
        values, errors = [], []
        handle = self.probe.ping("timeout").then(values.append).catch(errors.append)
        self.now[0] += 6
        self.client.update()
        self.network.pump()
        self.assertEqual(values, [])
        self.assertIsInstance(errors[0], TimeoutError)
        self.assertTrue(handle.is_finished)
        handle = self.probe.ping("once").then(values.append)
        self.network.pump()
        reply = self.network.sent[-1][3][WIRE_DATA_KEY]
        self.client.receive(reply, {"source_node": Node.SERVER})
        self.assertEqual(len(values), 1)

    def test_late_response_cannot_win_before_update_expires_it(self):
        handle = self.probe.ping("late")
        self.now[0] += 6
        self.network.pump()
        self.assertIsInstance(handle.error, TimeoutError)

    def test_response_matches_contract_and_requested_player(self):
        handle = self.server_module.ctx.rpc.request(Target.client("-one"), ReversePing, PingRequest("hello"))
        forged = Envelope(
            MessageKind.RPC_RESPONSE,
            handle.request_id,
            ReversePing.name,
            Target.server(),
            PingResponse("spoof", "-two").to_wire(),
        )
        with self.assertRaises(AuthorizationError):
            self.server.receive(
                self.server.codec.dumps(forged.to_wire()), {"source_node": Node.CLIENT, "player_id": "-two"}
            )
        forged.name = "wrong.contract"
        with self.assertRaises(AuthorizationError):
            self.server.receive(
                self.server.codec.dumps(forged.to_wire()), {"source_node": Node.CLIENT, "player_id": "-one"}
            )
        self.assertTrue(handle.is_pending)
        self.network.pump()
        self.assertEqual(handle.result.text, "hello")

    def test_missing_identity_malformed_packets_and_shutdown_are_isolated(self):
        handle = self.probe.ping("not delivered")
        data = dict(self.network.pending[0][3])
        data.pop("__id__")
        data["player_id"] = "-two"
        self.server.transport._from_client(data)
        self.assertTrue(handle.is_pending)
        for bad in ({}, [], {WIRE_DATA_KEY: "{", "__id__": "-one"}):
            self.server.transport._from_client(bad)
        self.server.shutdown()
        self.server.transport._from_client(data)
        self.assertEqual(self.server_system.listeners, [])

    def test_network_cannot_relay_or_inject_local_targets(self):
        for target in (Target.local(), Target.client("-two"), Target.all_clients()):
            envelope = Envelope(MessageKind.RPC_REQUEST, "bad", Ping.name, target, PingRequest("bad").to_wire())
            with self.assertRaises(AuthorizationError):
                self.server.receive(
                    self.server.codec.dumps(envelope.to_wire()), {"source_node": Node.CLIENT, "player_id": "-one"}
                )
        value = Envelope(
            MessageKind.RPC_REQUEST, "bad", Ping.name, Target.server(), PingRequest("bad").to_wire()
        ).to_wire()
        value[HEADER_KEY]["route"] = {"origin": {"node": Node.SERVER, "player_id": "-two"}}
        with self.assertRaises(ProtocolError):
            self.server.receive(self.server.codec.dumps(value), {"source_node": Node.CLIENT, "player_id": "-one"})

    def test_sources_routes_and_rpc_fanout_are_restricted(self):
        with self.assertRaises(AuthorizationError):
            self.probe.ctx.message.send(Target.server(), Notice, NoticePayload("spoof"))
        with self.assertRaises(ProtocolError):
            self.probe.ctx.rpc.request(Target.client("-two"), Ping, PingRequest("bad"))
        for target in (Target.clients(["-one", "-two"]), Target.all_clients()):
            with self.assertRaises(ProtocolError):
                self.server_module.ctx.rpc.request(target, ReversePing, PingRequest("bad"))
        with self.assertRaises(AuthorizationError):
            self.server.receive("{}", {"source_node": Node.SERVER})

    def test_handler_authorization_and_typed_error_response(self):
        self.server.modules.catalog.register(ReverseClient)
        self.server.update()
        envelope = Envelope(
            MessageKind.RPC_REQUEST, "source", ReversePing.name, Target.server(), PingRequest("bad").to_wire()
        )
        self.server.receive(
            self.server.codec.dumps(envelope.to_wire()), {"source_node": Node.CLIENT, "player_id": "-one"}
        )
        reply = Envelope.from_wire(self.server.codec.loads(self.network.sent[-1][3][WIRE_DATA_KEY]))
        self.assertEqual(reply.error["code"], "authorization_error")
        self.assertEqual(reply.target.player_id, "-one")

    def test_missing_handler_returns_error(self):
        handle = self.server_module.ctx.rpc.request(Target.client("-two"), ReversePing, PingRequest("missing"))
        self.network.pump()
        self.assertIsInstance(handle.error, ProtocolError)

    def test_handler_errors_are_typed_and_internal_details_are_hidden(self):
        @module("allurix_framework.example.server")
        class FailingServer(Module):
            @rpc.handler(Ping)
            def ping(self, call, payload):
                if payload.text == "business":
                    raise BusinessError("denied", {"secret": "not sent"})
                raise ValueError("internal detail")

        self.server.modules.catalog.register(FailingServer)
        self.server.update()
        business = self.probe.ping("business")
        internal = self.probe.ping("unexpected")
        self.network.pump()
        self.assertIsInstance(business.error, BusinessError)
        self.assertIsNone(business.error.details)
        self.assertEqual(internal.error.code, "internal_error")
        self.assertEqual(internal.error.message, "internal handler error")

    def test_stop_fails_requests_cancels_timers_and_unlistens(self):
        callbacks = []
        handle = self.probe.ping("pending").catch(callbacks.append)
        self.probe.ctx.timers.schedule(1, callbacks.append, "timer should not run")
        self.probe.ctx.engine_events.listen("engine", "engine", "test", self.probe.notice)
        self.client.shutdown()
        self.now[0] += 10
        self.client.timers.tick()
        self.network.pump()
        self.assertIsInstance(handle.error, TransportError)
        self.assertEqual(len(callbacks), 1)
        self.assertEqual(self.client_system.listeners, [])

    def test_catalogs_are_independent_in_one_vm(self):
        original = config.ENABLE_EXAMPLE
        try:
            config.ENABLE_EXAMPLE = True
            first, second, server = client_catalog(), client_catalog(), server_catalog()
        finally:
            config.ENABLE_EXAMPLE = original
        first.register(ClientProbe)
        self.assertIsNone(second.get("test.client"))
        self.assertIsNone(server.get("allurix_framework.example.client"))
        self.assertIsNotNone(first.get("allurix_framework.example.client"))
        self.assertFalse(config.ENABLE_EXAMPLE)

    def test_dependency_proxy_and_hot_replacement_preserve_state(self):
        starts = []

        @module("test.state")
        class Stateful(Module):
            def __init__(self):
                Module.__init__(self)
                self.count = 0

            def on_start(self, ctx):
                starts.append("start")
                ctx.timers.schedule(1, self.bump)
                ctx.engine_events.listen("engine", "engine", "bump", self.on_engine)

            def bump(self):
                self.count += 1

            def on_engine(self, args):
                self.bump()

            def value(self):
                return self.count

        @module("test.dependent", requires=(Stateful,))
        class Dependent(Module):
            def on_start(self, ctx):
                self.state = ctx.use(Stateful)

        self.server.modules.catalog.register(Stateful)
        self.server.modules.catalog.register(Dependent)
        self.server.update()
        instance = self.server.modules.instance("test.state")
        proxy = self.server.modules.instance("test.dependent").state

        @module("test.state")
        class Updated(Stateful):
            def bump(self):
                self.count += 10

        self.server.modules.catalog.register(Updated)
        self.server.update()
        self.now[0] += 2
        self.server.update()
        self.server_system.emit("engine", "engine", "bump", {})
        self.assertIs(self.server.modules.instance("test.state"), instance)
        self.assertEqual(proxy.value(), 20)
        self.assertEqual(starts, ["start"])

    def test_local_event_fanout(self):
        values = []

        @module("test.events.one")
        class First(Module):
            @events.handler(LocalEvent)
            def changed(self, call, payload):
                values.append(("one", payload.text))

        @module("test.events.two")
        class Second(Module):
            @events.handler(LocalEvent)
            def changed(self, call, payload):
                values.append(("two", payload.text))

        self.server.modules.catalog.register(First)
        self.server.modules.catalog.register(Second)
        self.server.update()
        self.server_module.ctx.events.publish(Target.local(), LocalEvent, NoticePayload("changed"))
        self.assertEqual(sorted(values), [("one", "changed"), ("two", "changed")])

    def test_start_failure_cleans_listeners_timers_and_pending_requests(self):
        failed = []

        @module("test.broken")
        class Broken(Module):
            def on_start(self, ctx):
                ctx.timers.schedule(1, failed.append, "timer")
                ctx.engine_events.listen("engine", "engine", "notice", self.notice)
                ctx.rpc.request(Target.client("-one"), ReversePing, PingRequest("pending")).catch(failed.append)
                raise ValueError("start failed")

            def notice(self, args):
                pass

        system = FakeSystem(Network(), Node.SERVER)
        runtime = Runtime(Node.SERVER, ServerTransport(system), ModuleCatalog((Broken,)), clock=self.clock)
        with self.assertRaises(ValueError):
            runtime.start()
        self.assertFalse(runtime.started)
        self.assertEqual(system.listeners, [])
        self.assertEqual(runtime.requests.pending_count, 0)
        self.assertEqual(len(failed), 1)
        self.assertEqual(runtime.timers._heap, [])

    def test_stopped_runtime_rejects_new_work(self):
        self.client.shutdown()
        with self.assertRaises(TransportError):
            self.probe.ping("after stop")
        self.assertEqual(self.client.requests.pending_count, 0)
        self.assertEqual(len(self.network.sent), 0)

    def test_inherited_handlers_survive_hot_replacement(self):
        @module("allurix_framework.example.server")
        class Updated(ServerExampleModule):
            pass

        self.server.modules.catalog.register(Updated)
        self.server.update()
        handle = self.probe.ping("inherited")
        self.network.pump()
        self.assertEqual(handle.result.text, "inherited")

    def test_startup_local_events_do_not_start_modules_twice(self):
        starts = []

        @module("startup.first")
        class First(Module):
            def on_start(self, ctx):
                starts.append("first")
                ctx.events.publish(Target.local(), LocalEvent, NoticePayload("starting"))

            @events.handler(LocalEvent)
            def changed(self, call, payload):
                pass

        @module("startup.second")
        class Second(Module):
            def on_start(self, ctx):
                starts.append("second")

        runtime = Runtime(
            Node.SERVER, ServerTransport(FakeSystem(Network(), Node.SERVER)), ModuleCatalog((First, Second))
        )
        try:
            runtime.start()
            self.assertEqual(starts, ["first", "second"])
        finally:
            runtime.shutdown()


class ModelTests(unittest.TestCase):
    def test_schema_types_unknown_fields_and_nested_models(self):
        class Child(WireModel):
            fields = (("value", Integer(minimum=0, maximum=10)),)

        class Parent(WireModel):
            fields = (("children", List(Model(Child), max_items=2)),)

        value = Parent([Child(3)])
        self.assertEqual(Parent.from_wire(value.to_wire()).children[0].value, 3)
        for raw in ({}, {"value": True}, {"value": 11}, {"value": 1, "extra": "bad"}):
            with self.assertRaises(ValidationError):
                Child.from_wire(raw)
        with self.assertRaises(ValidationError):
            Parent.from_wire({"children": [{"value": "wrong"}]})

    def test_wire_limits_reject_unsafe_values(self):
        codec = CanonicalCodec(WireLimits(max_bytes=128, max_string_bytes=20, max_depth=3, max_collection=4))
        cyclic = []
        cyclic.append(cyclic)
        for value in (float("nan"), float("inf"), object(), cyclic, [1, 2, 3, 4, 5], "x" * 21):
            with self.assertRaises(ValidationError):
                codec.dumps(value)
        for encoded in ("{", "x" * 129):
            with self.assertRaises(ValidationError):
                codec.loads(encoded)
        text = json.dumps(["\u4f60".decode("unicode_escape")] * 3, ensure_ascii=False)
        with self.assertRaises(ValidationError):
            CanonicalCodec(WireLimits(max_bytes=len(text))).loads(text)

    def test_nonfinite_timeouts_and_duplicate_handlers_are_rejected(self):
        from allurix_framework._core.request import RequestManager
        from allurix_framework._core.contract import get_contract_spec
        from allurix_framework._core.registry import HandlerRegistry

        for timeout in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ProtocolError):
                RequestManager().create("owner", timeout=timeout)

            class InvalidTimeout(Ping):
                pass

            InvalidTimeout.timeout = timeout
            with self.assertRaises(ProtocolError):
                get_contract_spec(InvalidTimeout)

        @module("duplicate")
        class Duplicate(Module):
            @message.handler(Notice)
            def first(self, call, payload):
                pass

            @message.handler(Notice)
            def second(self, call, payload):
                pass

        with self.assertRaises(ProtocolError):
            HandlerRegistry().register_module("duplicate", Duplicate, Duplicate())

    def test_unicode_error_text_and_malformed_remote_errors(self):
        from allurix_framework._core.errors import error_from_wire

        text = "\u64cd\u4f5c\u5931\u8d25".decode("unicode_escape")
        error = BusinessError(text)
        self.assertEqual(str(error).decode("utf-8"), text)
        self.assertEqual(error_from_wire(error.to_wire()).message, text)
        for value in ({}, {"code": [], "message": "bad"}, {"code": "business_error", "message": {}}):
            self.assertIsInstance(error_from_wire(value), ProtocolError)

    def test_missing_and_cyclic_dependencies_fail_before_start(self):
        @module("test.dependency", requires=("missing",))
        class Missing(Module):
            pass

        @module("test.cycle.one", requires=("test.cycle.two",))
        class One(Module):
            pass

        @module("test.cycle.two", requires=(One,))
        class Two(Module):
            pass

        for classes in ((Missing,), (One, Two)):
            runtime = Runtime(Node.SERVER, ServerTransport(FakeSystem(Network(), Node.SERVER)), ModuleCatalog(classes))
            with self.assertRaises(ProtocolError):
                runtime.start()
            self.assertEqual(runtime.transport.system.listeners, [])


class EntryTests(unittest.TestCase):
    def test_modmain_registration_system_update_and_destroy(self):
        network = Network()
        registrations = []
        saved = {}
        names = (
            "mod",
            "mod.common",
            "mod.common.mod",
            "mod.client",
            "mod.client.extraClientApi",
            "mod.server",
            "mod.server.extraServerApi",
        )
        created = ("allurix_framework.modMain", "allurix_framework.client.system", "allurix_framework.server.system")

        class ServerBase(FakeSystem):
            def __init__(self, namespace, system_name):
                FakeSystem.__init__(self, network, Node.SERVER)

        class ClientBase(FakeSystem):
            def __init__(self, namespace, system_name):
                FakeSystem.__init__(self, network, Node.CLIENT, "-one")

        class Mod(object):
            @staticmethod
            def Binding(**kwargs):
                return lambda cls: cls

            @staticmethod
            def InitServer():
                return lambda function: function

            InitClient = InitServer

        def register(namespace, name, path):
            registrations.append((namespace, name, path))

        try:
            for name in names:
                saved[name] = sys.modules.get(name)
                value = types.ModuleType(name)
                value.__path__ = []
                sys.modules[name] = value
                if "." in name:
                    parent, child = name.rsplit(".", 1)
                    setattr(sys.modules[parent], child, value)
            sys.modules["mod.common.mod"].Mod = Mod
            sys.modules["mod.server.extraServerApi"].GetServerSystemCls = lambda: ServerBase
            sys.modules["mod.client.extraClientApi"].GetClientSystemCls = lambda: ClientBase
            sys.modules["mod.client.extraClientApi"].GetLocalPlayerId = lambda: "-one"
            for name in ("mod.server.extraServerApi", "mod.client.extraClientApi"):
                sys.modules[name].RegisterSystem = register
            entry = importlib.import_module("allurix_framework.modMain").AllurixFrameworkMod()
            entry.init_server()
            entry.init_client()
            self.assertEqual(
                registrations,
                [
                    (config.MOD_NAMESPACE, config.SERVER_SYSTEM_NAME, config.SERVER_SYSTEM_PATH),
                    (config.MOD_NAMESPACE, config.CLIENT_SYSTEM_NAME, config.CLIENT_SYSTEM_PATH),
                ],
            )
            self.assertNotIn("allurix_framework.client.system", sys.modules)
            self.assertNotIn("allurix_framework.server.system", sys.modules)
            systems = []
            for namespace, name, path in registrations:
                module_path, class_name = path.rsplit(".", 1)
                cls = getattr(importlib.import_module(module_path), class_name)
                system = cls(namespace, name)
                systems.append(system)
                system.Update()
                self.assertTrue(system.runtime.started)
                self.assertEqual(system.updates, 1)
            sys.modules["mod.server.extraServerApi"].GetSystem = lambda namespace, name: systems[0]
            sys.modules["mod.client.extraClientApi"].GetSystem = lambda namespace, name: systems[1]
            from allurix_framework.diagnostics.mcdk import mcdk_test_status

            for side in (False, True):
                status = mcdk_test_status(side)
                self.assertTrue(status["ok"])
                self.assertEqual(status["core_module"], "allurix_framework._core.runtime")
                self.assertEqual(status["protocol_module"], "allurix_framework._protocol.example")
            for system in reversed(systems):
                system.Destroy()
                self.assertFalse(system.runtime.started)
                self.assertTrue(system.destroyed)
                self.assertEqual(system.listeners, [])
        finally:
            for name in created:
                sys.modules.pop(name, None)
            for name, previous in saved.items():
                if previous is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = previous
