# coding=utf-8
from types import FunctionType

from .errors import ProtocolError
from .logger import logger
from .registry import HandlerDeclaration, HandlerRegistry
from .request import RequestManager


def _module_id(value):
    # type: (object) -> str
    if isinstance(value, basestring):
        return value
    module_id = getattr(value, "__allurix_module_id__", None)
    if module_id:
        return module_id
    return "__missing__:%s.%s" % (getattr(value, "__module__", ""), getattr(value, "__name__", repr(value)))


class Module(object):
    auto_ready = True

    def __init__(self):
        # type: () -> None
        self.ctx = None  # type: ModuleContext
        self._ready = False  # type: bool

    def is_ready(self):
        # type: () -> bool
        """返回 Module 当前是否已完成运行期初始化。"""
        return self._ready

    def _set_ready(self, ready):
        # type: (bool) -> None
        """更新 Module 当前的运行期就绪状态。"""
        self._ready = bool(ready)

    def on_start(self, ctx):
        # type: (ModuleContext) -> None
        return None

    def on_update(self, now=None):
        # type: (float) -> None
        return None

    def on_stop(self):
        # type: () -> None
        return None

    def method_callback(self, method_name):
        # type: (str) -> Callable[..., object]
        """返回稳定回调，并在每次调用时解析 Module 的最新方法。"""
        if not isinstance(method_name, basestring) or not callable(getattr(self, method_name, None)):
            raise ProtocolError("module callback is invalid: %s" % method_name)

        def invoke(*args, **kwargs):
            # type: (*object, **object) -> object
            return getattr(self, method_name)(*args, **kwargs)

        return invoke


class ModuleDescriptor(object):
    def __init__(self, module_id, display_name, module_class, requires):
        # type: (str, str, type, tuple) -> None
        self.module_id = module_id
        self.display_name = display_name
        self.module_class = module_class
        self.requires = tuple(_module_id(item) for item in requires)


class ModuleCatalog(object):
    def __init__(self, module_classes=()):
        # type: (tuple[type, ...]) -> None
        self._descriptors = {}
        self._order = []
        self.revision = 0
        for module_class in module_classes:
            self.register(module_class)

    def register(self, module_class):
        # type: (type) -> ModuleDescriptor
        descriptor = getattr(module_class, "__allurix_descriptor__", None)
        if descriptor is None or descriptor.module_class is not module_class:
            raise ProtocolError("catalog requires a decorated Module class")
        if descriptor.module_id not in self._descriptors:
            self._order.append(descriptor.module_id)
        self._descriptors[descriptor.module_id] = descriptor
        self.revision += 1
        return descriptor

    def get(self, module_id):
        # type: (str) -> ModuleDescriptor
        return self._descriptors.get(module_id)

    def descriptors(self):
        # type: () -> list
        return [self._descriptors[module_id] for module_id in self._order if module_id in self._descriptors]


def module(module_id, name=None, requires=()):
    # type: (str, str, tuple) -> FunctionType
    if not isinstance(module_id, basestring) or not module_id:
        raise ProtocolError("module id must be non-empty text")

    def decorate(module_class):
        # type: (type) -> type
        if not isinstance(module_class, type) or not issubclass(module_class, Module):
            raise ProtocolError("@module requires a Module subclass")
        module_class.__allurix_module_id__ = module_id
        descriptor = ModuleDescriptor(module_id, name or module_id, module_class, requires)
        module_class.__allurix_descriptor__ = descriptor
        return module_class

    return decorate


class _HandlerNamespace(object):
    def __init__(self, kind):
        # type: (str) -> None
        self.kind = kind

    def handler(self, contract):
        # type: (type) -> FunctionType
        declaration = HandlerDeclaration(self.kind, contract)

        def decorate(function):
            # type: (FunctionType) -> FunctionType
            declarations = list(getattr(function, "__allurix_handler_declarations__", ()))
            declarations.append(declaration)
            function.__allurix_handler_declarations__ = tuple(declarations)
            return function

        return decorate


rpc = _HandlerNamespace("rpc")
message = _HandlerNamespace("message")
events = _HandlerNamespace("event")


class ModuleProxy(object):
    def __init__(self, manager, module_id):
        # type: (ModuleManager, str) -> None
        self._manager = manager
        self._module_id = module_id

    def _current_instance(self):
        # type: () -> Module
        return self._manager.instance(self._module_id)

    def __getattr__(self, name):
        # type: (str) -> object
        if name.startswith("_"):
            raise AttributeError(name)

        def invoke(*args, **kwargs):
            # type: (*object, **object) -> object
            descriptor = self._manager.descriptor(self._module_id)
            instance = self._manager.instance(self._module_id)
            function = None
            for owner in descriptor.module_class.__mro__:
                if name in owner.__dict__:
                    function = owner.__dict__[name]
                    break
            if isinstance(function, staticmethod):
                return function.__func__(*args, **kwargs)
            if isinstance(function, classmethod):
                return function.__func__(descriptor.module_class, *args, **kwargs)
            if function is None or not callable(function):
                raise AttributeError(name)
            return function(instance, *args, **kwargs)

        return invoke


class ModuleContext(object):
    def __init__(self, manager, module_id):
        # type: (ModuleManager, str) -> None
        self._manager = manager
        self.module_id = module_id
        self.rpc = None
        self.message = None
        self.events = None
        self.engine_events = None
        self.timers = None
        self.logger = None
        self.node = None

    def use(self, module_type):
        # type: (type) -> ModuleProxy
        module_id = _module_id(module_type)
        if self._manager.instance(module_id) is None:
            raise ProtocolError("module is not active: %s" % module_id)
        return self._manager.proxy(module_id)

    def try_use(self, module_type):
        # type: (type) -> ModuleProxy
        module_id = _module_id(module_type)
        if self._manager.instance(module_id) is None:
            return None
        return self._manager.proxy(module_id)


class ModuleManager(object):
    def __init__(self, catalog, handler_registry, enabled=None, context_factory=None, request_manager=None):
        # type: (ModuleCatalog, HandlerRegistry, tuple, object, RequestManager) -> None
        self.catalog = catalog
        self.handler_registry = handler_registry
        self.enabled = None if enabled is None else set(enabled)
        self.context_factory = context_factory
        self.request_manager = request_manager
        self._instances = {}
        self._contexts = {}
        self._descriptors = {}
        self._start_order = []
        self._catalog_revision = -1
        self._proxies = {}

    def _enabled_descriptors(self):
        # type: () -> dict
        available = dict((descriptor.module_id, descriptor) for descriptor in self.catalog.descriptors())
        if self.enabled is None:
            return available

        enabled = {}

        def include(module_id):
            # type: (str) -> None
            # 启动配置只列业务入口；依赖由 Module 声明递归补齐。
            descriptor = available.get(module_id)
            if descriptor is None or module_id in enabled:
                return
            enabled[module_id] = descriptor
            for dependency in descriptor.requires:
                include(dependency)

        for module_id in self.enabled:
            if module_id not in available:
                raise ProtocolError("enabled module is not registered: %s" % module_id)
            include(module_id)
        return enabled

    def _resolve_order(self, descriptors):
        # type: (dict) -> list
        order = []
        visiting = set()
        visited = set()

        def visit(module_id):
            # type: (str) -> None
            if module_id in visited:
                return
            if module_id in visiting:
                raise ProtocolError("cyclic module dependency: %s" % module_id)
            descriptor = descriptors.get(module_id)
            if descriptor is None:
                raise ProtocolError("missing module dependency: %s" % module_id)
            visiting.add(module_id)
            for dependency in descriptor.requires:
                visit(dependency)
            visiting.remove(module_id)
            visited.add(module_id)
            order.append(module_id)

        for descriptor in self.catalog.descriptors():
            if descriptor.module_id in descriptors:
                visit(descriptor.module_id)
        return order

    def _make_context(self, module_id):
        # type: (str) -> ModuleContext
        if self.context_factory is not None:
            return self.context_factory(self, module_id)
        return ModuleContext(self, module_id)

    def start(self):
        # type: () -> None
        descriptors = self._enabled_descriptors()
        order = self._resolve_order(descriptors)
        try:
            for module_id in order:
                descriptor = descriptors[module_id]
                instance = descriptor.module_class()
                context = self._make_context(module_id)
                self.handler_registry.register_module(module_id, descriptor.module_class, instance)
                self._instances[module_id] = instance
                self._contexts[module_id] = context
                self._descriptors[module_id] = descriptor
                self._start_order.append(module_id)
                instance.ctx = context
                instance.on_start(context)
                if instance.auto_ready:
                    instance._set_ready(True)
                logger.info("Module", "%s module registered" % module_id)
        except Exception:
            self.stop(swallow_errors=True)
            raise
        self._catalog_revision = self.catalog.revision

    def stop(self, swallow_errors=False):
        # type: (bool) -> None
        errors = []
        for module_id in reversed(self._start_order):
            instance = self._instances.get(module_id)
            if instance is not None:
                try:
                    instance._set_ready(False)
                except Exception as e:
                    errors.append(e)
                    logger.error("Module", "failed to unset ready for %s: %s" % (module_id, e))
                try:
                    instance.on_stop()
                except Exception as e:
                    errors.append(e)
                    logger.error("Module", "failed on_stop for %s: %s" % (module_id, e))
                try:
                    context = self._contexts.get(module_id)
                    timers = getattr(context, "timers", None)
                    if timers is not None:
                        timers.clear()
                    engine_events = getattr(context, "engine_events", None)
                    if engine_events is not None:
                        engine_events.clear()
                except Exception as e:
                    errors.append(e)
                    logger.error("Module", "failed context cleanup for %s: %s" % (module_id, e))
                try:
                    self.handler_registry.unregister_module(module_id)
                    if self.request_manager is not None:
                        self.request_manager.fail_owner(module_id)
                except Exception as e:
                    errors.append(e)
                    logger.error("Module", "failed unregister for %s: %s" % (module_id, e))
        self._instances = {}
        self._contexts = {}
        self._descriptors = {}
        self._start_order = []
        if errors and not swallow_errors:
            raise errors[0]

    def update(self, now=None):
        # type: (float) -> None
        for module_id in list(self._start_order):
            instance = self._instances.get(module_id)
            if instance is not None:
                instance.on_update(now)

    def refresh(self):
        # type: () -> int
        if self._catalog_revision == self.catalog.revision:
            return 0
        replaced = 0

        # ─── 层次 A：已有 Module 保留实例状态并替换实现 ─────────────────────
        for module_id in list(self._start_order):
            current = self._descriptors[module_id]
            latest = self.catalog.get(module_id)
            if latest is None or latest.module_class is current.module_class:
                continue
            instance = self._instances[module_id]
            try:
                instance.__class__ = latest.module_class
            except TypeError:
                logger.error("Module", "%s module cannot preserve its instance during hot update" % module_id)
                continue
            self.handler_registry.register_module(module_id, latest.module_class, instance, hot_update=True)
            self._descriptors[module_id] = latest
            suffix = " (dependency changes require restart)" if latest.requires != current.requires else ""
            logger.info("Module", "%s module hot-updated%s" % (module_id, suffix))
            replaced += 1

        # ─── 层次 B：新增 Module 热加载 ─────────────────────────────────────
        enabled = self._enabled_descriptors()
        existing = set(self._start_order)
        new_ids = [mid for mid in enabled if mid not in existing]
        if new_ids:
            # 对新 Module 做依赖排序，只保留其依赖已在 _start_order 中的
            for module_id in self._resolve_order(enabled):
                if module_id not in existing and module_id in set(new_ids):
                    descriptor = enabled[module_id]
                    # 检查依赖是否已启动
                    deps_met = all(dep in existing for dep in descriptor.requires)
                    if not deps_met:
                        logger.error("Module", "%s skipped: unmet dependencies" % module_id)
                        continue
                    instance = descriptor.module_class()
                    context = self._make_context(module_id)
                    self.handler_registry.register_module(module_id, descriptor.module_class, instance)
                    self._instances[module_id] = instance
                    self._contexts[module_id] = context
                    self._descriptors[module_id] = descriptor
                    self._start_order.append(module_id)
                    existing.add(module_id)
                    try:
                        instance.ctx = context
                        instance.on_start(context)
                        if instance.auto_ready:
                            instance._set_ready(True)
                    except Exception:
                        logger.error("Module", "%s on_start failed during hot-add" % module_id)
                        self._cleanup_module(module_id)
                        continue
                    logger.info("Module", "%s module hot-added" % module_id)
                    replaced += 1

        self._catalog_revision = self.catalog.revision
        return replaced

    def _cleanup_module(self, module_id):
        # type: (str) -> None
        """移除启动失败的热加载模块。"""
        instance = self._instances.get(module_id)
        if instance is not None:
            instance._set_ready(False)
        context = self._contexts.pop(module_id, None)
        if self.request_manager is not None:
            self.request_manager.fail_owner(module_id)
        if context is not None:
            timers = getattr(context, "timers", None)
            if timers is not None:
                timers.clear()
            engine_events = getattr(context, "engine_events", None)
            if engine_events is not None:
                engine_events.clear()
        self.handler_registry.unregister_module(module_id)
        self._instances.pop(module_id, None)
        self._descriptors.pop(module_id, None)
        if module_id in self._start_order:
            self._start_order.remove(module_id)

    def descriptor(self, module_id):
        # type: (str) -> ModuleDescriptor
        return self._descriptors.get(module_id)

    def instance(self, module_id):
        # type: (str) -> Module
        return self._instances.get(module_id)

    def proxy(self, module_id):
        # type: (str) -> ModuleProxy
        if module_id not in self._proxies:
            self._proxies[module_id] = ModuleProxy(self, module_id)
        return self._proxies[module_id]
