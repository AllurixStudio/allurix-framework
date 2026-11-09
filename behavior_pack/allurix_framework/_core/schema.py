# coding=utf-8
"""配置数据的声明式校验；不依赖 SDK，错误保留完整字段路径。"""
import copy
import datetime
import json
import math
import re

from .errors import ValidationError
from .text import TextHelper

MISSING = object()
MAX_DEPTH = 64


def fail(path, reason):
    # type: (str, str) -> None
    """跨字段规则使用相对路径；嵌套 Schema 自动补齐父路径。"""
    path = TextHelper.to_text(path)
    reason = TextHelper.to_text(reason)
    raise ValidationError(TextHelper.format_text("%s: %s", path or "$", reason), {"path": path, "reason": reason})


def join_path(parent, key):
    # type: (str, object) -> unicode
    if isinstance(key, (int, long)):
        return TextHelper.format_text("%s[%s]", parent, key)
    try:
        return TextHelper.format_text("%s.%s", parent, key) if parent else TextHelper.to_text(key)
    except UnicodeError:
        fail(parent, "invalid UTF-8 field name")


def _depth(path, depth):
    # type: (str, int) -> None
    if depth > MAX_DEPTH:
        fail(path, "maximum nesting depth exceeded")


def _parse(spec, value, path, depth):
    # type: (object, object, str, int) -> object
    _depth(path, depth)
    if not isinstance(spec, (Field, Schema)):
        spec = spec()
    return spec._parse(value, path, depth)


class Field(object):
    def __init__(self, optional=False, default=MISSING, nullable=False):
        # type: (bool, object, bool) -> None
        self.optional = optional
        self.default = default
        self.nullable = nullable

    def parse(self, value, path=""):
        # type: (object, str) -> object
        return self._parse(value, path, 0)

    def initial(self):
        # type: () -> object
        """模型构造时的缺省值；未声明默认值返回 MISSING。"""
        return copy.deepcopy(self.default) if self.default is not MISSING else MISSING

    def valid(self, value):
        # type: (object) -> bool
        """旧布尔校验入口复用解析规则，不改变调用方的错误文案或原值。"""
        try:
            self.parse(value)
            return True
        except ValidationError:
            return False

    def _parse(self, value, path, depth):
        # type: (object, str, int) -> object
        _depth(path, depth)
        if value is MISSING:
            if self.default is not MISSING:
                value = copy.deepcopy(self.default)
            elif self.optional:
                return MISSING
            else:
                fail(path, "required field")
        if value is None:
            if self.nullable:
                return None
            fail(path, "null is not allowed")
        return self._value(value, path, depth)

    def _value(self, value, path, depth):
        # type: (object, str, int) -> object
        raise NotImplementedError


class Text(Field):
    def __init__(
        self,
        min_length=None,
        max_length=None,
        strip=True,
        forbid="",
        choices=None,
        empty=False,
        pattern=None,
        as_unicode=True,
        nonblank=False,
        **kwargs
    ):
        # type: (object, object, bool, str, object, bool, object, bool, bool, **object) -> None
        Field.__init__(self, **kwargs)
        self.minimum = (0 if empty else 1) if min_length is None else min_length
        self.maximum = max_length
        self.strip = strip
        self.forbid = TextHelper.to_text(forbid)
        self.choices = choices
        self.pattern = re.compile(pattern) if isinstance(pattern, basestring) else pattern
        self.as_unicode = as_unicode
        self.nonblank = nonblank

    def _value(self, value, path, depth):
        # type: (object, str, int) -> unicode
        if not isinstance(value, basestring):
            fail(path, "expected text")
        try:
            value = TextHelper.to_text(value) if self.as_unicode else value
        except UnicodeError:
            fail(path, "invalid UTF-8 text")
        if self.strip:
            value = value.strip()
        if len(value) < self.minimum or self.maximum is not None and len(value) > self.maximum:
            fail(path, "text length out of range")
        if self.nonblank and not value.strip():
            fail(path, "text must not be blank")
        if any(character in value for character in self.forbid):
            fail(path, "forbidden character")
        if self.choices is not None and value not in self.choices:
            fail(path, "unsupported choice")
        if self.pattern is not None:
            matched = self.pattern.match(value)
            if matched is None or matched.end() != len(value):
                fail(path, "invalid text format")
        return value


class Number(Field):
    def __init__(self, minimum=None, maximum=None, exclusive_minimum=False, finite=True, **kwargs):
        # type: (object, object, bool, bool, **object) -> None
        Field.__init__(self, **kwargs)
        self.minimum = minimum
        self.maximum = maximum
        self.exclusive_minimum = exclusive_minimum
        self.finite = finite

    def _value(self, value, path, depth):
        # type: (object, str, int) -> object
        if isinstance(value, bool) or not isinstance(value, (int, long, float)):
            fail(path, "expected number")
        if self.finite and isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            fail(path, "expected finite number")
        if self.minimum is not None and value < self.minimum:
            fail(path, TextHelper.format_text("must be >= %s", self.minimum))
        if self.minimum is not None and self.exclusive_minimum and value == self.minimum:
            fail(path, TextHelper.format_text("must be > %s", self.minimum))
        if self.maximum is not None and value > self.maximum:
            fail(path, TextHelper.format_text("must be <= %s", self.maximum))
        return value


class Integer(Number):
    def _value(self, value, path, depth):
        # type: (object, str, int) -> int
        if isinstance(value, bool) or not isinstance(value, (int, long)):
            fail(path, "expected integer")
        return Number._value(self, value, path, depth)


class Boolean(Field):
    def _value(self, value, path, depth):
        # type: (object, str, int) -> bool
        if not isinstance(value, bool):
            fail(path, "expected boolean")
        return value


class Choice(Field):
    def __init__(self, options, **kwargs):
        # type: (object, **object) -> None
        Field.__init__(self, **kwargs)
        self.options = tuple(options)

    def _value(self, value, path, depth):
        # type: (object, str, int) -> object
        if isinstance(value, basestring):
            return Text(strip=False, empty=True, choices=self.options)._value(value, path, depth)
        for option in self.options:
            same_type = type(value) is type(option) or (
                isinstance(value, (int, long))
                and not isinstance(value, bool)
                and isinstance(option, (int, long))
                and not isinstance(option, bool)
            )
            if same_type and value == option:
                return value
        fail(path, "unsupported choice")


def _text_tree(value):
    # type: (object) -> object
    """引擎 NBT 文本可能是 UTF-8 字节；统一为 unicode，避免与 unicode 混合序列化时按 ASCII 解码失败。"""
    if isinstance(value, str):
        return TextHelper.to_text(value)
    if isinstance(value, dict):
        return dict((_text_tree(key), _text_tree(item)) for key, item in value.items())
    if isinstance(value, (list, tuple)):
        return [_text_tree(item) for item in value]
    return value


class Json(Field):
    def __init__(self, strict=True, max_depth=MAX_DEPTH, **kwargs):
        # type: (bool, int, **object) -> None
        Field.__init__(self, **kwargs)
        self.strict = strict
        self.max_depth = max_depth

    def _value(self, value, path, depth):
        # type: (object, str, int) -> object
        if isinstance(value, basestring):
            try:
                value = json.loads(TextHelper.to_text(value) if self.strict else value)
            except (ValueError, UnicodeError, RuntimeError):
                fail(path, "invalid JSON")
        if self.strict:
            self._validate(value, path, depth)
        else:
            # Non-strict JSON uses the standard library's serialization rules.
            try:
                json.dumps(_text_tree(value), ensure_ascii=False, separators=(",", ":"))
            except (TypeError, ValueError, OverflowError, RuntimeError, UnicodeError):
                fail(path, "expected JSON serializable value")
        return value

    def dumps(self, value, path=""):
        # type: (object, str) -> str
        parsed = self.parse(value, path)
        if isinstance(value, basestring):
            return value
        try:
            return json.dumps(_text_tree(parsed), ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError, OverflowError, RuntimeError, UnicodeError):
            fail(path, "expected JSON serializable value")

    def _validate(self, value, path, depth):
        # type: (object, str, int) -> None
        _depth(path, depth)
        if depth > self.max_depth:
            fail(path, "maximum JSON nesting depth exceeded")
        if isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, basestring):
                    fail(path, "JSON keys must be text")
                self._validate(item, join_path(path, key), depth + 1)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                self._validate(item, join_path(path, index), depth + 1)
        elif isinstance(value, float):
            Number()._value(value, path, depth)
        elif value is not None and not isinstance(value, (basestring, bool, int, long)):
            fail(path, "expected JSON value")


class DateTime(Field):
    def __init__(self, fmt="%Y-%m-%dT%H:%M:%S", tz="Asia/Shanghai", zoned_text=False, **kwargs):
        # type: (str, str, bool, **object) -> None
        Field.__init__(self, **kwargs)
        if tz not in ("UTC", "Asia/Shanghai"):
            raise ValueError("unsupported timezone")
        self.fmt = fmt
        self.offset = datetime.timedelta(hours=8 if tz == "Asia/Shanghai" else 0)
        self.zoned_text = zoned_text

    def _value(self, value, path, depth):
        # type: (object, str, int) -> datetime.datetime
        if self.zoned_text:
            # Zoned text keeps second precision and requires an explicit UTC offset.
            text = Text().parse(value, path)
            matched = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(Z|[+-]\d{2}:\d{2})$", text)
            if matched is None or matched.end() != len(text):
                fail(path, "expected zoned ISO datetime")
            zone = matched.group(7)
            seconds = 0
            if zone != "Z":
                hours, minutes = int(zone[1:3]), int(zone[4:6])
                if hours > 23 or minutes > 59:
                    fail(path, "invalid timezone offset")
                seconds = (1 if zone[0] == "+" else -1) * (hours * 3600 + minutes * 60)
            try:
                value = datetime.datetime(*(int(part) for part in matched.groups()[:6]))
                return value - datetime.timedelta(seconds=seconds) + self.offset
            except (ValueError, OverflowError):
                fail(path, "datetime out of range")
        utc = False
        if isinstance(value, basestring):
            try:
                text = TextHelper.to_text(value)
                utc = text.endswith("Z")
                value = datetime.datetime.strptime(text[:-1] if utc else text, self.fmt)
            except (ValueError, UnicodeError):
                fail(path, "expected ISO datetime")
        if not isinstance(value, datetime.datetime):
            fail(path, "expected datetime or ISO text")
        try:
            if value.utcoffset() is not None:
                value = value.replace(tzinfo=None) - value.utcoffset()
                utc = True
            return value + self.offset if utc else value
        except (ValueError, OverflowError):
            fail(path, "datetime out of range")


class List(Field):
    def __init__(self, of, min_items=0, max_items=None, unique=False, unique_by=None, allow_tuple=False, **kwargs):
        # type: (object, int, object, bool, Optional[str], bool, **object) -> None
        Field.__init__(self, **kwargs)
        self.of = of
        self.minimum = min_items
        self.maximum = max_items
        self.unique = unique
        # 按元素的同名键（dict）或属性（协议模型）去重，如 List(Model(X), unique_by="code")。
        self.unique_by = unique_by
        self.allow_tuple = allow_tuple

    def _value(self, value, path, depth):
        # type: (object, str, int) -> list
        if not isinstance(value, (list, tuple) if self.allow_tuple else list):
            fail(path, "expected list")
        if len(value) < self.minimum or self.maximum is not None and len(value) > self.maximum:
            fail(path, "list length out of range")
        result = []
        keys = []
        for index, item in enumerate(value):
            location = join_path(path, index)
            parsed = _parse(self.of, item, location, depth + 1)
            if self.unique_by is not None:
                key = parsed[self.unique_by] if isinstance(parsed, dict) else getattr(parsed, self.unique_by)
                if key in keys:
                    fail(join_path(location, self.unique_by), "duplicate value")
                keys.append(key)
            elif self.unique and parsed in result:
                fail(location, "duplicate item")
            result.append(parsed)
        return result


class Mapping(Field):
    def __init__(self, schema, **kwargs):
        # type: (object, **object) -> None
        Field.__init__(self, **kwargs)
        self.schema = schema

    def _value(self, value, path, depth):
        # type: (object, str, int) -> dict
        return _parse(self.schema, value, path, depth + 1)


class DictOf(Field):
    def __init__(self, key, value, **kwargs):
        # type: (object, object, **object) -> None
        Field.__init__(self, **kwargs)
        self.key = key
        self.value = value

    def _value(self, value, path, depth):
        # type: (object, str, int) -> dict
        if not isinstance(value, dict):
            fail(path, "expected mapping")
        result = {}
        for key, item in value.items():
            location = join_path(path, key) if isinstance(key, (basestring, int, long)) else path
            parsed = _parse(self.key, key, location, depth + 1)
            try:
                hash(parsed)
            except TypeError:
                fail(location, "mapping key must be hashable")
            if parsed in result:
                fail(location, "duplicate normalized key")
            result[parsed] = _parse(self.value, item, location, depth + 1)
        return result


class Tagged(Field):
    def __init__(self, field, cases, **kwargs):
        # type: (str, dict, **object) -> None
        Field.__init__(self, **kwargs)
        self.field = field
        self.cases = dict(cases)

    def _value(self, value, path, depth):
        # type: (object, str, int) -> dict
        if not isinstance(value, dict):
            fail(path, "expected mapping")
        tag = value.get(self.field)
        try:
            case = self.cases.get(tag)
        except TypeError:
            case = None
        if case is None:
            fail(join_path(path, self.field), "missing or unsupported discriminator")
        return _parse(case, value, path, depth + 1)


class Schema(object):
    def __init__(self, fields, unknown="reject", check=None):
        # type: (dict, str, Optional[Callable[[dict], object]]) -> None
        if unknown not in ("reject", "drop"):
            raise ValueError("unknown must be reject or drop")
        self.fields = dict(fields)
        self.unknown = unknown
        self.check = check

    def parse(self, value, path=""):
        # type: (object, str) -> dict
        return self._parse(value, path, 0)

    def _parse(self, value, path, depth):
        # type: (object, str, int) -> dict
        _depth(path, depth)
        if not isinstance(value, dict):
            fail(path, "expected mapping")
        for key in value:
            if not isinstance(key, basestring):
                fail(path, "field names must be text")
            if key not in self.fields and self.unknown == "reject":
                fail(join_path(path, key), "unknown field")
        result = {}
        for key, field in self.fields.items():
            parsed = _parse(field, value.get(key, MISSING), join_path(path, key), depth + 1)
            if parsed is not MISSING:
                result[key] = parsed
        if self.check is not None:
            try:
                if self.check(result) is False:
                    fail("", "cross-field check failed")
            except ValidationError as error:
                details = error.details if isinstance(error.details, dict) else {}
                relative = details.get("path", "")
                location = join_path(path, relative) if relative else path
                fail(location, details.get("reason", error.message))
        return result
