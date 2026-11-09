# coding=utf-8
import json
import math

from .constants import DEFAULT_MAX_COLLECTION, DEFAULT_MAX_DEPTH, DEFAULT_MAX_ENVELOPE_BYTES, DEFAULT_MAX_STRING_BYTES
from .errors import ValidationError
from .schema import MISSING, Field, fail, join_path

integer_types = (int, long)
string_types = (str, unicode)
text_type = unicode


class WireLimits(object):
    def __init__(
        self,
        max_bytes=DEFAULT_MAX_ENVELOPE_BYTES,
        max_depth=DEFAULT_MAX_DEPTH,
        max_collection=DEFAULT_MAX_COLLECTION,
        max_string_bytes=DEFAULT_MAX_STRING_BYTES,
    ):
        # type: (int, int, int, int) -> None
        self.max_bytes = int(max_bytes)
        self.max_depth = int(max_depth)
        self.max_collection = int(max_collection)
        self.max_string_bytes = int(max_string_bytes)


def _normalize_string(value, limits):
    # type: (str, WireLimits) -> unicode
    if not isinstance(value, string_types):
        raise ValidationError("wire string required")
    if not isinstance(value, text_type):
        try:
            value = value.decode("utf-8")
        except (UnicodeDecodeError, AttributeError):
            raise ValidationError("wire string must be valid UTF-8")
    if len(value.encode("utf-8")) > limits.max_string_bytes:
        raise ValidationError("wire string exceeds limit")
    return value


def _to_primitive(value, limits, depth, active):
    # type: (object, WireLimits, int, set) -> object
    if depth > limits.max_depth:
        raise ValidationError("wire nesting exceeds limit")
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, integer_types):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValidationError("non-finite float is not supported")
        return value
    if isinstance(value, string_types):
        return _normalize_string(value, limits)

    identity = id(value)
    if identity in active:
        raise ValidationError("cyclic wire value")

    if isinstance(value, WireModel):
        active.add(identity)
        try:
            return value._to_wire(limits, depth, active)
        finally:
            active.remove(identity)

    if isinstance(value, list):
        if len(value) > limits.max_collection:
            raise ValidationError("wire collection exceeds limit")
        active.add(identity)
        try:
            return [_to_primitive(item, limits, depth + 1, active) for item in value]
        finally:
            active.remove(identity)

    if isinstance(value, dict):
        if len(value) > limits.max_collection:
            raise ValidationError("wire collection exceeds limit")
        active.add(identity)
        try:
            result = {}
            for key, item in value.items():
                normalized_key = _normalize_string(key, limits)
                result[normalized_key] = _to_primitive(item, limits, depth + 1, active)
            return result
        finally:
            active.remove(identity)

    raise ValidationError("unsupported wire type: %s" % value.__class__.__name__)


class _WireModelType(type):
    """类定义时检查字段声明并派生 wire_fields；声明错误在导入时暴露。"""

    def __new__(mcs, name, bases, namespace):
        # type: (str, tuple, dict) -> type
        cls = type.__new__(mcs, name, bases, namespace)
        names = []
        for entry in cls.fields:
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise TypeError("%s.fields entries must be (name, field) pairs" % name)
            field_name, field = entry
            if not isinstance(field_name, str) or field_name.startswith("_") or not isinstance(field, Field):
                raise TypeError("%s declares an invalid field: %r" % (name, field_name))
            if field_name in names:
                raise TypeError("%s declares duplicate field: %s" % (name, field_name))
            names.append(field_name)
        cls.wire_fields = tuple(names)
        return cls


class WireModel(object):
    """协议模型：fields 按 (名称, schema 字段) 有序声明，跨字段规则写在 check。

    构造同函数传参：位置参数按声明顺序填充，其余按字段名，缺省取字段 default。validate 把解析结果
    写回属性（文本统一 unicode、嵌套 dict 解码为模型）；from_wire 要求字段齐全且无未知字段。
    """

    __metaclass__ = _WireModelType
    fields = ()
    wire_fields = ()

    def __init__(self, *args, **values):
        # type: (*object, **object) -> None
        name = self.__class__.__name__
        if len(args) > len(self.wire_fields):
            raise TypeError("%s takes at most %d fields" % (name, len(self.wire_fields)))
        for field_name, value in zip(self.wire_fields, args):
            if field_name in values:
                raise TypeError("%s got multiple values for field: %s" % (name, field_name))
            values[field_name] = value
        unknown = sorted(set(values) - set(self.wire_fields))
        if unknown:
            raise TypeError("%s got unknown fields: %s" % (name, ", ".join(unknown)))
        for field_name, field in self.fields:
            value = values[field_name] if field_name in values else field.initial()
            if value is MISSING:
                raise TypeError("%s missing field: %s" % (name, field_name))
            setattr(self, field_name, value)

    def check(self):
        # type: () -> None
        """跨字段规则，用 fail(相对字段路径, 原因) 报错；调用时各字段已按声明解析。"""
        return None

    def validate(self, path=""):
        # type: (str) -> None
        for name, field in self.fields:
            setattr(self, name, field.parse(getattr(self, name), join_path(path, name)))
        try:
            self.check()
        except ValidationError as error:
            details = error.details if isinstance(error.details, dict) else {}
            relative = details.get("path", "")
            fail(join_path(path, relative) if relative else path, details.get("reason", error.message))

    @classmethod
    def from_wire(cls, values, path=""):
        # type: (object, str) -> WireModel
        if not isinstance(values, dict):
            fail(path, "expected mapping")
        for key in values:
            if key not in cls.wire_fields:
                fail(join_path(path, key), "unknown field")
        for name in cls.wire_fields:
            if name not in values:
                fail(join_path(path, name), "missing field")
        model = cls(**dict((str(key), value) for key, value in values.items()))
        model.validate(path)
        return model

    def _to_wire(self, limits, depth, active):
        # type: (WireLimits, int, set) -> dict
        self.validate()
        return dict((name, _to_primitive(getattr(self, name), limits, depth + 1, active)) for name in self.wire_fields)

    def to_wire(self, limits=None):
        # type: (WireLimits) -> dict
        limits = limits or WireLimits()
        return _to_primitive(self, limits, 0, set())


class Model(Field):
    """嵌套协议模型字段：进程内传实例，线上传 dict；两者都解析为已校验的模型实例。"""

    def __init__(self, model, **kwargs):
        # type: (type, **object) -> None
        Field.__init__(self, **kwargs)
        self.model = model

    def _value(self, value, path, depth):
        # type: (object, str, int) -> WireModel
        if isinstance(value, dict):
            return self.model.from_wire(value, path)
        if not isinstance(value, self.model):
            fail(path, "expected %s" % self.model.__name__)
        value.validate(path)
        return value


class CanonicalCodec(object):
    def __init__(self, limits=None):
        # type: (WireLimits) -> None
        self.limits = limits or WireLimits()

    def dumps(self, value):
        # type: (object) -> str
        primitive = _to_primitive(value, self.limits, 0, set())
        try:
            encoded = json.dumps(primitive, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as error:
            raise ValidationError("cannot encode wire value: %s" % error)
        # 非 ASCII 原样输出为 UTF-8 字节：中文占 3 字节而非 \uXXXX 的 6 字节；Py2 统一返回 str，长度即字节数。
        if not isinstance(encoded, str):
            encoded = encoded.encode("utf-8")
        if len(encoded) > self.limits.max_bytes:
            raise ValidationError("encoded wire value exceeds limit")
        return encoded

    def loads(self, encoded):
        # type: (str) -> object
        if not isinstance(encoded, string_types):
            raise ValidationError("encoded wire value must be text")
        if len(encoded.encode("utf-8") if isinstance(encoded, unicode) else encoded) > self.limits.max_bytes:
            raise ValidationError("encoded wire value exceeds limit")
        try:
            value = json.loads(encoded)
        except (TypeError, ValueError) as error:
            raise ValidationError("invalid JSON: %s" % error)
        return _to_primitive(value, self.limits, 0, set())
