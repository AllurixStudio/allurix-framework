# coding=utf-8
"""运行时总线的一次性任务调度器。

任务按绝对执行时间放入最小堆。空闲时每次 tick 只读取时间并比较堆顶；不扫描全部
任务，也不依赖引擎 AddTimer。模块通过 ModuleTimers 获取受自身生命周期约束的视图，
模块停止时遗留任务会自动取消。
"""
import heapq
import time
import traceback

from .logger import logger


class TimerHandle(object):
    def __init__(self, callback, args, kwargs):
        # type: (Callable[..., None], tuple, dict) -> None
        self.callback = callback
        self.args = args
        self.kwargs = kwargs
        self.active = True

    def cancel(self):
        # type: () -> bool
        if not self.active:
            return False
        self.active = False
        return True


class TimerScheduler(object):
    def __init__(self, clock=None):
        # type: (object) -> None
        self._clock = clock or time.time
        self._heap = []
        self._sequence = 0

    def schedule(self, delay, callback, *args, **kwargs):
        # type: (float, Callable[..., None], *object, **object) -> TimerHandle
        """在 delay 秒后调度一次 callback，返回可取消的 TimerHandle。"""
        delay = float(delay)
        if delay < 0:
            raise ValueError("timer delay must not be negative")
        return self.schedule_at(self._clock() + delay, callback, *args, **kwargs)

    def schedule_at(self, execute_at, callback, *args, **kwargs):
        # type: (float, Callable[..., None], *object, **object) -> TimerHandle
        """在本地 time.time 时间戳 execute_at 到达后调度一次 callback。"""
        if not callable(callback):
            raise TypeError("timer callback must be callable")
        handle = TimerHandle(callback, args, kwargs)
        self._sequence += 1
        # sequence 消除同一时间戳时对回调对象的比较需求，兼容 Python 2.7。
        heapq.heappush(self._heap, (float(execute_at), self._sequence, handle))
        return handle

    def tick(self, now=None):
        # type: (float) -> int
        """执行已到期任务，返回本次实际执行的回调数量。"""
        now = self._clock() if now is None else now
        executed = 0
        while self._heap and self._heap[0][0] <= now:
            _, _, handle = heapq.heappop(self._heap)
            if not handle.active:
                continue
            handle.active = False
            executed += 1
            try:
                handle.callback(*handle.args, **handle.kwargs)
            except Exception:
                logger.error("Timer", "callback failed:\n%s" % traceback.format_exc())
        return executed

    def clear(self):
        # type: () -> None
        """取消全部未执行任务；用于运行时关闭的最终兜底。"""
        for _, _, handle in self._heap:
            handle.cancel()
        self._heap = []


class ModuleTimers(object):
    """绑定单个模块生命周期的 TimerScheduler 视图。"""

    def __init__(self, scheduler):
        # type: (TimerScheduler) -> None
        self._scheduler = scheduler
        self._handles = set()

    def schedule(self, delay, callback, *args, **kwargs):
        # type: (float, Callable[..., None], *object, **object) -> TimerHandle
        return self._schedule(self._scheduler.schedule, delay, callback, args, kwargs)

    def schedule_at(self, execute_at, callback, *args, **kwargs):
        # type: (float, Callable[..., None], *object, **object) -> TimerHandle
        return self._schedule(self._scheduler.schedule_at, execute_at, callback, args, kwargs)

    def cancel(self, handle):
        # type: (TimerHandle) -> bool
        self._handles.discard(handle)
        return handle.cancel()

    def clear(self):
        # type: () -> None
        """取消模块尚未执行的全部任务。"""
        for handle in list(self._handles):
            handle.cancel()
        self._handles = set()

    def _schedule(self, schedule_function, when, callback, args, kwargs):
        # type: (Callable[..., TimerHandle], float, Callable[..., None], tuple, dict) -> TimerHandle
        holder = {}
        owner = getattr(callback, "im_self", None) or getattr(callback, "__self__", None)
        function = getattr(callback, "im_func", None) or getattr(callback, "__func__", None)
        method_name = getattr(function, "__name__", None)

        def invoke():
            # type: () -> None
            handle = holder.get("handle")
            if handle is not None:
                self._handles.discard(handle)
            # 延迟触发时按名称取方法，避免继续调用热更新前的 bound method。
            current = getattr(owner, method_name) if owner is not None and method_name else callback
            current(*args, **kwargs)

        handle = schedule_function(when, invoke)
        holder["handle"] = handle
        self._handles.add(handle)
        return handle
