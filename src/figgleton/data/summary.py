from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Sequence

import pandas as pd

from .readers import load_file
from .store import Dataset, save
from .transforms import apply, as_dataset


def raw_dataset(raw: Any, columns: Sequence[str] | None = None, column: str = "value", **read: Any) -> Dataset:
    if isinstance(raw, (str, Path)):
        return load_file(raw, columns=columns, **read)
    ds = as_dataset(raw, column=column)
    if columns is not None:
        if len(columns) != ds.frame.shape[1]:
            raise ValueError(f"summarize: {ds.frame.shape[1]} columns but {len(columns)} names given")
        ds = ds.derive(ds.frame.set_axis(list(columns), axis=1))
    return ds


def summarize(name: str, raw: Any, how: str | Sequence[str] | Callable[[Dataset], Any], *,
              root: str | Path | None = None, attrs: dict | None = None, columns: Sequence[str] | None = None,
              column: str = "value", read: dict | None = None, **meta: Any) -> Path:
    ds = raw_dataset(raw, columns, column, **(read or {}))
    rows = len(ds)
    if callable(how):
        out = how(ds)
        if isinstance(out, pd.DataFrame) or not isinstance(out, Dataset):
            out = ds.derive(as_dataset(out).frame)
        recipe = getattr(how, "__name__", "callable")
    else:
        out = apply(ds, how)
        recipe = how if isinstance(how, str) else "; ".join(how)
    info = {"summary": {"recipe": recipe, "raw_rows": rows}}
    if isinstance(raw, (str, Path)):
        info["summary"]["raw"] = Path(raw).name
    return save(name, out, root=root, attrs={**info, **(attrs or {})}, **meta)
