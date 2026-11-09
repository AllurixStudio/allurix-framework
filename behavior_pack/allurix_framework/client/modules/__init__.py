# coding=utf-8
from ... import config
from ..._core import ModuleCatalog


def create_catalog():
    # type: () -> ModuleCatalog
    catalog = ModuleCatalog()
    if config.ENABLE_EXAMPLE:
        from .example import ClientExampleModule

        catalog.register(ClientExampleModule)
    return catalog
