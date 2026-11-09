# coding=utf-8
from .errors import ProtocolError


class _EngineEventListener(object):
    def __init__(self, owner, method_name):
        # type: (object, str) -> None
        self.owner = owner
        self.method_name = method_name

    def invoke(self, *args):
        # type: (*object) -> object
        return getattr(self.owner, self.method_name)(*args)


class EngineEventFacade(object):
    def __init__(self, system):
        # type: (object) -> None
        self.system = system
        self._listeners = []

    @property
    def available(self):
        # type: () -> bool
        return (
            self.system is not None
            and callable(getattr(self.system, "ListenForEvent", None))
            and callable(getattr(self.system, "UnListenForEvent", None))
        )

    def listen(self, namespace, system_name, event_name, callback):
        # type: (str, str, str, Callable[..., None]) -> None
        if not self.available:
            raise ProtocolError("engine event system is unavailable")
        owner = getattr(callback, "im_self", None)
        function = getattr(callback, "im_func", None)
        method_name = getattr(function, "__name__", None)
        if owner is None or not method_name:
            raise ProtocolError("engine event callback must be a bound method")
        listener = _EngineEventListener(owner, method_name)
        registration = (namespace, system_name, event_name, listener, listener.invoke)
        self.system.ListenForEvent(*registration)
        self._listeners.append(registration)

    def clear(self):
        # type: () -> None
        errors = []
        listeners, self._listeners = self._listeners, []
        for listener in reversed(listeners):
            try:
                self.system.UnListenForEvent(*listener)
            except Exception as error:
                errors.append(error)
        if errors:
            raise errors[0]
