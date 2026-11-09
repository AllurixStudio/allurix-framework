# coding=utf-8
"""Run with Python 2.7: python -B tools/check.py."""
from __future__ import print_function

import ast
import io
import json
import os
import sys
import unittest
import uuid

sys.dont_write_bytecode = True
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BEHAVIOR = os.path.join(ROOT, "behavior_pack")
PACKAGE = os.path.join(BEHAVIOR, "allurix_framework")


def read_json(relative_path):
    # type: (str) -> object
    with io.open(os.path.join(ROOT, relative_path), encoding="utf-8") as stream:
        return json.load(stream)


def check_layout():
    # type: () -> None
    behavior = read_json("behavior_pack/manifest.json")
    resource = read_json("resource_pack/manifest.json")
    seen = set()
    for manifest, module_type, world in (
        (behavior, "data", "world_behavior_packs.json"),
        (resource, "resources", "world_resource_packs.json"),
    ):
        assert manifest["format_version"] == 2
        assert manifest["header"]["name"]
        assert manifest["modules"][0]["type"] == module_type
        for section in [manifest["header"]] + manifest["modules"]:
            value = section["uuid"]
            uuid.UUID(value)
            assert value not in seen, "duplicate pack/module UUID"
            seen.add(value)
        references = read_json(world)
        assert len(references) == 1
        assert references[0]["pack_id"] == manifest["header"]["uuid"]
        assert references[0]["version"] == manifest["header"]["version"]
    assert behavior["dependencies"] == [{"uuid": resource["header"]["uuid"], "version": resource["header"]["version"]}]
    assert read_json("studio.json")["EditName"] == "allurix-framework"
    assert read_json("studio.json")["NameSpace"] == "allurix_framework"
    assert read_json("work.mcscfg")["Name"] == "allurix-framework"
    for name in os.listdir(ROOT):
        assert not name.startswith(("behavior_pack_", "resource_pack_")), "legacy pack name remains"
    sys.path.insert(0, BEHAVIOR)
    from allurix_framework import config

    assert list(map(int, config.MOD_VERSION.split("."))) == behavior["header"]["version"]
    for path in (config.CLIENT_SYSTEM_PATH, config.SERVER_SYSTEM_PATH):
        parts = path.split(".")
        assert os.path.isfile(os.path.join(BEHAVIOR, *parts[:-1]) + ".py"), path
    assert not os.path.isdir(os.path.join(ROOT, "libs")), "addon must use one shared package"
    for name in ("_core", "_protocol"):
        assert os.path.isfile(os.path.join(PACKAGE, name, "__init__.py")), name
    for name in ("core", "protocols"):
        assert not os.path.exists(os.path.join(PACKAGE, name)), "legacy shared package remains"
    assert not any(name.startswith("mod.") for name in sys.modules), "shared imports loaded an SDK side"


def check_python():
    # type: () -> int
    count = 0
    for directory, dirs, files in os.walk(ROOT):
        dirs[:] = [name for name in dirs if name not in (".git", "__pycache__", "dist")]
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(directory, name)
            with open(path, "rb") as stream:
                source = stream.read()
            compile(source, path, "exec")
            tree = ast.parse(source, path)
            relative = os.path.relpath(path, PACKAGE).replace("\\", "/")
            shared = relative.startswith(("_core/", "_protocol/")) or relative in ("__init__.py", "config.py")
            for node in ast.walk(tree):
                imports = []
                if isinstance(node, ast.Import):
                    imports = [item.name for item in node.names]
                elif isinstance(node, ast.ImportFrom):
                    imports = [node.module or ""]
                for imported in imports:
                    assert not imported.startswith(("lobbyGame", "master.", "service.", "netgame", "_nightbreak"))
                    if shared:
                        assert not imported.startswith(("mod.", "client", "server")), path
                    if relative.startswith("client/"):
                        assert not imported.startswith(("mod.server", "server")), path
                    if relative.startswith("server/"):
                        assert not imported.startswith(("mod.client", "client")), path
            if path.startswith(PACKAGE + os.sep):
                assert "secret" not in name.lower(), "secret module packaged in addon"
            count += 1
    return count


def main():
    # type: () -> int
    if sys.version_info[:2] != (2, 7):
        print("Use Python 2.7; this check intentionally compiles the actual game runtime syntax.")
        return 2
    check_layout()
    count = check_python()
    print("Layout, UUIDs, shared-package boundaries and Python 2.7 compilation: %d files OK" % count)
    suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests"), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2, buffer=True).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
