# coding=utf-8
import time


class Logger(object):
    @staticmethod
    def _text(value):
        # type: (object) -> str
        if isinstance(value, unicode):
            return value.encode("ascii", "backslashreplace")
        if isinstance(value, str):
            try:
                value.decode("ascii")
                return value
            except UnicodeDecodeError:
                return value.decode("utf-8", "replace").encode("ascii", "backslashreplace")
        return str(value)

    @staticmethod
    def _timestamp():
        # type: () -> str
        now = time.time()
        return "%s,%03d" % (time.strftime("%H:%M:%S", time.localtime(now)), int((now - int(now)) * 1000))

    @staticmethod
    def _write(level, component, message):
        # type: (str, str, str) -> None
        line = "[%s]<AllurixFramework>[%s][%s] %s" % (
            Logger._timestamp(),
            Logger._text(level),
            Logger._text(component).upper(),
            Logger._text(message),
        )
        print(line)

    def info(self, component, message):
        # type: (str, str) -> None
        self._write("INFO", component, message)

    def debug(self, component, message):
        # type: (str, str) -> None
        self._write("DEBUG", component, message)

    def success(self, component, message):
        # type: (str, str) -> None
        self._write("INFO", component, message)

    def warning(self, component, message):
        # type: (str, str) -> None
        self._write("WARNING", component, message)

    def error(self, component, message):
        # type: (str, str) -> None
        self._write("ERROR", component, message)

    @staticmethod
    def ready(component):
        # type: (str) -> None
        Logger._write("INFO", component, "========== RUNTIME READY ==========")


logger = Logger()
