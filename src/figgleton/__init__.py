from __future__ import annotations

from .data.meta import ColumnMeta, Quantity, err, family, flag, key, series, text
from .data.store import Dataset, catalog, load, save
from .data.readers import load_file, melt, records
from .data.summary import summarize
from .data import transforms
from .diagram.glyphs import glyph
from .stylesheet import Stylesheet, stylesheet

__version__ = "1.0.0"

LAZY = {"Kind": ("kinds.base", "Kind"), "Mark": ("style.theme", "Mark"), "ink": ("diagram.ink", None)}


def __getattr__(name: str):
    if name not in LAZY:
        raise AttributeError(f"module 'figgleton' has no attribute {name!r}")
    import importlib
    mod_name, attr = LAZY[name]
    mod = importlib.import_module(f"{__name__}.{mod_name}")
    return mod if attr is None else getattr(mod, attr)


__all__ = ["ColumnMeta", "Quantity", "Dataset", "save", "load", "catalog", "err", "family", "flag", "key",
           "series", "text", "glyph", "__version__", "load_file", "melt", "records", "summarize", "transforms",
           "stylesheet", "Stylesheet", "Kind", "Mark", "ink"]
