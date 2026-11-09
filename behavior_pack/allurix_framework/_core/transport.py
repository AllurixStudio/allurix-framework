# coding=utf-8
import traceback

from .constants import Node, WIRE_DATA_KEY
from .errors import FrameworkError, ProtocolError
from .logger import logger
from .wire import string_types


class Transport(object):
    def __init__(self, system, node_type, player_id=None):
        # type: (object, str, str) -> None
        self.system = system
        self.node_type = node_type
        self.player_id = player_id
        self.receiver = None  # type: Callable[[str, dict], None]
        self._listeners = []  # type: list[tuple]

    def start(self, receiver):
        # type: (Callable[[str, dict], None]) -> None
        if self.receiver is not None:
            return
        self.receiver = receiver
        try:
            self._start_listeners()
        except Exception:
            self.stop()
            raise

    def stop(self):
        # type: () -> None
        listeners, self._listeners = self._listeners, []
        self.receiver = None
        errors = []
        for listener in reversed(listeners):
            try:
                self.system.UnListenForEvent(*listener)
            except Exception as error:
                errors.append(error)
        if errors:
            raise errors[0]

    def _start_listeners(self):
        # type: () -> None
        raise NotImplementedError

    def _listen(self, namespace, system_name, event_name, callback):
        # type: (str, str, str, Callable[[dict], None]) -> None
        listener = (namespace, system_name, event_name, self, callback)
        self.system.ListenForEvent(*listener)
        self._listeners.append(listener)

    def _deliver(self, args, source_node):
        # type: (dict, str) -> None
        if self.receiver is None:
            return
        try:
            if not isinstance(args, dict) or WIRE_DATA_KEY not in args:
                raise ProtocolError("event is missing wire data")
            player_id = None
            if source_node == Node.CLIENT:
                player_id = args.get("__id__")
                if not isinstance(player_id, string_types) or not player_id:
                    raise ProtocolError("engine-injected player identity is missing")
            self.receiver(args[WIRE_DATA_KEY], {"source_node": source_node, "player_id": player_id})
        except FrameworkError as error:
            logger.warning(self.node_type, "rejected Notify: %s" % error)
        except Exception:
            logger.error(self.node_type, "Notify handler failed:\n%s" % traceback.format_exc())

    def send(self, target, encoded):
        # type: (Target, str) -> None
        raise NotImplementedError
