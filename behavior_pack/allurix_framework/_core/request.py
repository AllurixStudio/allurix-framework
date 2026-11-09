# coding=utf-8
import math
import time
import traceback
from uuid import uuid4

from .errors import ProtocolError, TimeoutError, TransportError


class RequestHandle(object):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"

    def __init__(self, request_id, owner, deadline):
        # type: (str, object, float) -> None
        self.request_id = request_id
        self.owner = owner
        self.deadline = deadline
        self.contract = None  # type: type
        self.target = None  # type: Target
        self._state = self.PENDING
        self._result = None
        self._error = None
        self._success_callbacks = []
        self._error_callbacks = []

    @property
    def is_pending(self):
        # type: () -> bool
        return self._state == self.PENDING

    @property
    def is_finished(self):
        # type: () -> bool
        return self._state != self.PENDING

    @property
    def result(self):
        # type: () -> object
        return self._result

    @property
    def error(self):
        # type: () -> object
        return self._error

    @staticmethod
    def _call(callback, value):
        # type: (Callable[[object], None], object) -> None
        try:
            callback(value)
        except Exception:
            traceback.print_exc()

    def then(self, callback):
        # type: (Callable[[object], None]) -> RequestHandle
        if not callable(callback):
            raise TypeError("then callback must be callable")
        if self._state == self.SUCCEEDED:
            self._call(callback, self._result)
        elif self._state == self.PENDING:
            self._success_callbacks.append(callback)
        return self

    def catch(self, callback):
        # type: (Callable[[object], None]) -> RequestHandle
        if not callable(callback):
            raise TypeError("catch callback must be callable")
        if self._state == self.FAILED:
            self._call(callback, self._error)
        elif self._state == self.PENDING:
            self._error_callbacks.append(callback)
        return self

    def _succeed(self, value):
        # type: (object) -> bool
        if not self.is_pending:
            return False
        self._state = self.SUCCEEDED
        self._result = value
        callbacks = self._success_callbacks
        self._success_callbacks = []
        self._error_callbacks = []
        for callback in callbacks:
            self._call(callback, value)
        return True

    def _fail(self, error):
        # type: (object) -> bool
        if not self.is_pending:
            return False
        self._state = self.FAILED
        self._error = error
        callbacks = self._error_callbacks
        self._success_callbacks = []
        self._error_callbacks = []
        for callback in callbacks:
            self._call(callback, error)
        return True


class RequestManager(object):
    def __init__(self, clock=None, id_factory=None):
        # type: (object, object) -> None
        self._clock = clock or time.time
        self._id_factory = id_factory or (lambda: uuid4().hex)
        self._pending = {}

    @property
    def pending_count(self):
        # type: () -> int
        return len(self._pending)

    def create(self, owner, request_id=None, timeout=5.0):
        # type: (object, str, float) -> RequestHandle
        request_id = request_id or self._id_factory()
        if request_id in self._pending:
            raise ProtocolError("duplicate request id: %s" % request_id)
        timeout = float(timeout)
        if timeout <= 0 or math.isnan(timeout) or math.isinf(timeout):
            raise ProtocolError("request timeout must be finite and positive")
        handle = RequestHandle(request_id, owner, self._clock() + timeout)
        self._pending[request_id] = handle
        return handle

    def get(self, request_id):
        # type: (str) -> RequestHandle
        return self._pending.get(request_id)

    def succeed(self, request_id, value):
        # type: (str, object) -> bool
        handle = self._pending.pop(request_id, None)
        if handle is None:
            return False
        return handle._succeed(value)

    def fail(self, request_id, error):
        # type: (str, object) -> bool
        handle = self._pending.pop(request_id, None)
        if handle is None:
            return False
        return handle._fail(error)

    def expire(self, now=None):
        # type: (float) -> int
        now = self._clock() if now is None else now
        expired = [request_id for request_id, handle in self._pending.items() if handle.deadline <= now]
        for request_id in expired:
            self.fail(request_id, TimeoutError("request timed out"))
        return len(expired)

    def fail_owner(self, owner, error=None):
        # type: (object, object) -> int
        request_ids = [request_id for request_id, handle in self._pending.items() if handle.owner == owner]
        for request_id in request_ids:
            self.fail(request_id, error or TransportError("request owner stopped"))
        return len(request_ids)

    def fail_all(self, error=None):
        # type: (object) -> int
        request_ids = list(self._pending.keys())
        for request_id in request_ids:
            self.fail(request_id, error or TransportError("runtime stopped"))
        return len(request_ids)
