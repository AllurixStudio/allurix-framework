# coding=utf-8
"""Python 2 共享业务文本组合。"""


class TextHelper(object):
    """业务文本在到达端点专属 API 边界前保持 Unicode。"""

    @staticmethod
    def to_text(value):
        # type: (basestring) -> unicode
        if isinstance(value, unicode):
            return value
        if isinstance(value, str):
            return value.decode("utf-8")
        raise TypeError("text value must be str or unicode")

    @staticmethod
    def format_text(template, *values):
        # type: (basestring, *object) -> unicode
        normalized = tuple(TextHelper.to_text(value) if isinstance(value, basestring) else value for value in values)
        return TextHelper.to_text(template) % normalized

    @staticmethod
    def join_text(separator, values):
        # type: (basestring, object) -> unicode
        return TextHelper.to_text(separator).join(TextHelper.to_text(value) for value in values)

    @staticmethod
    def to_engine_text(value):
        # type: (object) -> object
        """为 ModSDK API 递归地将 Unicode 文本转换为 UTF-8 字符串。"""
        if isinstance(value, dict):
            return dict(
                (TextHelper.to_engine_text(key), TextHelper.to_engine_text(item)) for key, item in value.items()
            )
        if isinstance(value, list):
            return [TextHelper.to_engine_text(item) for item in value]
        if isinstance(value, unicode):
            return value.encode("utf-8")
        return value
