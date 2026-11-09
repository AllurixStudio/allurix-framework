# coding=utf-8
from .contract import ContractSpec, get_contract_spec
from .errors import ProtocolError
from .logger import logger


class HandlerDeclaration(object):
    def __init__(self, kind, contract):
        # type: (str, type) -> None
        spec = get_contract_spec(contract)
        if spec.kind != kind:
            raise ProtocolError("%s handler cannot use %s contract" % (kind, spec.kind))
        self.kind = kind
        self.contract = contract


class HandlerEntry(object):
    def __init__(self, module_id, declaration, function, instance):
        # type: (str, HandlerDeclaration, object, object) -> None
        self.module_id = module_id
        self.declaration = declaration
        self.function = function
        self.instance = instance
        self.spec = get_contract_spec(declaration.contract)

    def invoke(self, call, payload):
        # type: (object, object) -> object
        return self.function(self.instance, call, payload)


def declarations_from_class(module_class):
    # type: (type) -> list
    attributes = {}
    for owner in reversed(module_class.__mro__):
        attributes.update(owner.__dict__)
    declarations = []
    for name, value in attributes.items():
        for declaration in getattr(value, "__allurix_handler_declarations__", ()):
            declarations.append((name, value, declaration))
    return declarations


class HandlerRegistry(object):
    def __init__(self):
        # type: () -> None
        self._single = {}
        self._events = {}
        self._module_entries = {}
        self._specs = {}

    def _build_entries(self, module_id, module_class, instance):
        # type: (str, object, object) -> list
        return [
            HandlerEntry(module_id, declaration, function, instance)
            for _, function, declaration in declarations_from_class(module_class)
        ]

    def register_module(self, module_id, module_class, instance, hot_update=False):
        # type: (str, object, object, bool) -> None
        entries = self._build_entries(module_id, module_class, instance)
        declared = set()
        for entry in entries:
            key = (entry.spec.kind, entry.spec.name)
            if entry.spec.kind in ("rpc", "message"):
                if key in declared:
                    raise ProtocolError("duplicate %s handler in module: %s" % key)
                declared.add(key)
                existing = self._single.get(key)
                if existing is not None and existing.module_id != module_id:
                    raise ProtocolError("duplicate %s handler: %s" % (entry.spec.kind, entry.spec.name))

        self.unregister_module(module_id)
        self._module_entries[module_id] = entries
        for entry in entries:
            key = (entry.spec.kind, entry.spec.name)
            self._specs[key] = entry.spec
            if entry.spec.kind == "event":
                self._events.setdefault(entry.spec.name, []).append(entry)
            else:
                self._single[key] = entry
            action = "hot-updated" if hot_update else "registered"
            logger.info(entry.spec.kind, "%s %s %s" % (entry.spec.name, entry.spec.kind, action))

    def unregister_module(self, module_id):
        # type: (str) -> None
        entries = self._module_entries.pop(module_id, ())
        for entry in entries:
            key = (entry.spec.kind, entry.spec.name)
            if entry.spec.kind == "event":
                event_entries = self._events.get(entry.spec.name, [])
                self._events[entry.spec.name] = [item for item in event_entries if item.module_id != module_id]
                if not self._events[entry.spec.name]:
                    del self._events[entry.spec.name]
                    self._specs.pop(key, None)
            else:
                current = self._single.get(key)
                if current is not None and current.module_id == module_id:
                    del self._single[key]
                    self._specs.pop(key, None)

    def get_spec(self, kind, name):
        # type: (str, str) -> ContractSpec
        return self._specs.get((kind, name))

    def invoke(self, kind, contract_or_name, call, payload):
        # type: (str, str, object, object) -> object
        if isinstance(contract_or_name, type):
            name = get_contract_spec(contract_or_name).name
        else:
            name = contract_or_name
        if kind == "event":
            entries = self._events.get(name, ())
            return [entry.invoke(call, payload) for entry in entries]
        entry = self._single.get((kind, name))
        if entry is None:
            raise ProtocolError("handler not found: %s" % name)
        return entry.invoke(call, payload)
