# coding=utf-8
"""MCDK self-test functions, invoked explicitly during development only."""
from .. import config
from .._core import CanonicalCodec, Node, Runtime
from .._protocol.example import PingRequest


def mcdk_test_status(is_client):
    # type: (bool) -> dict
    """Test real System registration and shared-package loading without changing game state."""
    if is_client:
        import mod.client.extraClientApi as api

        system_name = config.CLIENT_SYSTEM_NAME
        expected_node = Node.CLIENT
    else:
        import mod.server.extraServerApi as api

        system_name = config.SERVER_SYSTEM_NAME
        expected_node = Node.SERVER
    system = api.GetSystem(config.MOD_NAMESPACE, system_name)
    result = {
        "case": "framework_load",
        "side": expected_node,
        "ok": False,
        "system_name": system_name,
        "system_registered": system is not None,
    }
    if system is None:
        result["stage"] = "system_registration"
        return result
    runtime = getattr(system, "runtime", None)
    if not isinstance(runtime, Runtime):
        result["stage"] = "runtime_composition"
        return result
    codec = CanonicalCodec()
    payload = PingRequest.from_wire(codec.loads(codec.dumps(PingRequest("mcdk-load").to_wire())))
    result.update(
        {
            "stage": "ready",
            "runtime_started": runtime.started,
            "node": runtime.node_type,
            "core_module": Runtime.__module__,
            "protocol_module": PingRequest.__module__,
            "notify_listener_count": len(runtime.transport._listeners),
            "pending_requests": runtime.requests.pending_count,
            "active_modules": list(runtime.modules._start_order),
            "wire_round_trip": payload.text == "mcdk-load",
        }
    )
    result["ok"] = (
        result["runtime_started"]
        and result["node"] == expected_node
        and result["notify_listener_count"] > 0
        and result["wire_round_trip"]
    )
    return result
