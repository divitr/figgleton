from __future__ import annotations

import importlib
import pkgutil

from .base import REGISTRY, Kind, lookup, names, register

LOADED = False
FAILED: dict[str, str] = {}


def load_all() -> None:
    global LOADED
    if LOADED:
        return
    for mod in pkgutil.iter_modules(__path__):
        if mod.name not in ("base", "common"):
            try:
                importlib.import_module(f"{__name__}.{mod.name}")
            except Exception as exc:
                FAILED[mod.name] = f"{type(exc).__name__}: {exc}"
    try:
        from ..diagram import kinds as diagram_kinds
        diagram_kinds.load()
    except Exception as exc:
        FAILED["diagram"] = f"{type(exc).__name__}: {exc}"
    LOADED = True


__all__ = ["REGISTRY", "Kind", "lookup", "names", "register", "load_all"]
