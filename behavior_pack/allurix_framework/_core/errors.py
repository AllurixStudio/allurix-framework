# coding=utf-8
from .text import TextHelper


class FrameworkError(Exception):
    code = "framework_error"

    def __init__(self, message="", details=None):
        # type: (str, object) -> None
        self.message = TextHelper.to_text(message)
        Exception.__init__(self, self.message)
        self.details = details

    def __str__(self):
        # type: () -> str
        return self.message.encode("utf-8")

    def to_wire(self, include_details=False):
        # type: (bool) -> dict
        value = {"code": self.code, "message": self.message}
        if include_details and self.details is not None:
            value["details"] = self.details
        return value


class BusinessError(FrameworkError):
    code = "business_error"


class ValidationError(FrameworkError):
    code = "validation_error"


class AuthorizationError(FrameworkError):
    code = "authorization_error"


class ProtocolError(FrameworkError):
    code = "protocol_error"


class TransportError(FrameworkError):
    code = "transport_error"


class TimeoutError(FrameworkError):
    code = "timeout"


class InternalError(FrameworkError):
    code = "internal_error"


_ERROR_TYPES = dict(
    (error_type.code, error_type)
    for error_type in (
        BusinessError,
        ValidationError,
        AuthorizationError,
        ProtocolError,
        TransportError,
        TimeoutError,
        InternalError,
    )
)


def error_from_wire(value):
    # type: (dict) -> FrameworkError
    if (
        not isinstance(value, dict)
        or not isinstance(value.get("code"), basestring)
        or not isinstance(value.get("message"), basestring)
    ):
        return ProtocolError("invalid remote error")
    error_type = _ERROR_TYPES.get(value.get("code"), FrameworkError)
    return error_type(value.get("message", ""), value.get("details"))
