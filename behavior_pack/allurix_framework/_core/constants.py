# coding=utf-8


class Node(object):
    CLIENT = "client"
    SERVER = "server"
    ALL = (CLIENT, SERVER)


class MessageKind(object):
    RPC_REQUEST = "rpc_request"
    RPC_RESPONSE = "rpc_response"
    RPC_ERROR = "rpc_error"
    MESSAGE = "message"
    EVENT = "event"
    ALL = (RPC_REQUEST, RPC_RESPONSE, RPC_ERROR, MESSAGE, EVENT)


WIRE_DATA_KEY = "__allurix_wire__"
DEFAULT_MAX_ENVELOPE_BYTES = 256 * 1024
DEFAULT_MAX_DEPTH = 16
DEFAULT_MAX_COLLECTION = 4096
DEFAULT_MAX_STRING_BYTES = 64 * 1024
