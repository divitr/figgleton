from __future__ import annotations

from collections.abc import MutableMapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator

ACTIVE: ContextVar[Any] = ContextVar("figgleton_scope", default=None)
LOADING: ContextVar[Any] = ContextVar("figgleton_loading", default=None)
CHOSEN: ContextVar[Any] = ContextVar("figgleton_palette", default=None)


def active() -> Any:
    return ACTIVE.get()


def loading() -> Any:
    return LOADING.get()


@contextmanager
def using(sheet: Any) -> Iterator[Any]:
    token = ACTIVE.set(sheet)
    try:
        yield sheet
    finally:
        ACTIVE.reset(token)


def chosen() -> Any:
    return CHOSEN.get()


@contextmanager
def choosing(spec: Any) -> Iterator[Any]:
    token = CHOSEN.set(spec)
    try:
        yield spec
    finally:
        CHOSEN.reset(token)


@contextmanager
def collecting(sheet: Any) -> Iterator[Any]:
    a = ACTIVE.set(sheet)
    b = LOADING.set(sheet)
    try:
        yield sheet
    finally:
        LOADING.reset(b)
        ACTIVE.reset(a)


def defined(layer: str, key: Any) -> bool:
    sheet = ACTIVE.get()
    if sheet is None:
        return False
    return any(key in m for m in sheet.maps(layer))


class Layered(MutableMapping):
    def __init__(self, layer: str, base: dict | None = None) -> None:
        self.layer = layer
        self.base: dict = dict(base or {})

    def maps(self) -> tuple:
        sheet = ACTIVE.get()
        pick = CHOSEN.get()
        extra = (pick[self.layer],) if pick is not None and self.layer in pick else ()
        if sheet is None:
            return (*extra, self.base)
        house = getattr(sheet, "house", None)
        return (*sheet.maps(self.layer), *(house(self.layer) if house else ()), *extra, self.base)

    def target(self) -> dict:
        sheet = LOADING.get()
        return sheet.layers[self.layer] if sheet is not None else self.base

    def __getitem__(self, key: Any) -> Any:
        for m in self.maps():
            if key in m:
                return m[key]
        raise KeyError(key)

    def __contains__(self, key: object) -> bool:
        return any(key in m for m in self.maps())

    def __iter__(self) -> Iterator[Any]:
        seen: set = set()
        for m in reversed(self.maps()):
            for k in m:
                if k not in seen:
                    seen.add(k)
                    yield k

    def __len__(self) -> int:
        return sum(1 for _ in self)

    def __setitem__(self, key: Any, value: Any) -> None:
        self.target()[key] = value

    def __delitem__(self, key: Any) -> None:
        del self.target()[key]

    def __repr__(self) -> str:
        return f"Layered({self.layer!r}, {dict(self)!r})"


class Picked(Sequence):
    def __init__(self, table: Any, key: str) -> None:
        self.table = table
        self.key = key

    def items(self) -> tuple:
        return tuple(self.table[self.key])

    def __getitem__(self, i: Any) -> Any:
        return self.items()[i]

    def __len__(self) -> int:
        return len(self.items())

    def __eq__(self, other: object) -> bool:
        return self.items() == tuple(other) if isinstance(other, (Sequence, tuple)) else NotImplemented

    def __hash__(self) -> int:
        return hash(self.items())

    def __repr__(self) -> str:
        return f"Picked({self.key!r}, {self.items()!r})"


__all__ = ["ACTIVE", "LOADING", "CHOSEN", "Layered", "Picked", "active", "loading", "using", "collecting", "defined",
           "chosen", "choosing"]
