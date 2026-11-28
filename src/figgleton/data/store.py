from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .meta import ColumnMeta, Quantity, coerce

SUFFIX = ".meta.json"
FORMATS = (".parquet", ".csv", ".npz", ".json", ".h5", ".hdf5")
DEFAULT_ROOT = Path("figs") / "data"
LEVELS_MAX = 40


@dataclass
class Dataset:
    name: str
    frame: pd.DataFrame
    meta: dict[str, ColumnMeta] = field(default_factory=dict)
    attrs: dict[str, Any] = field(default_factory=dict)
    source: Path | None = None
    digest: str = ""

    def __len__(self) -> int:
        return len(self.frame)

    @property
    def columns(self) -> list[str]:
        return list(self.frame.columns)

    def has(self, name: str) -> bool:
        return name in self.frame.columns

    def col(self, name: str) -> np.ndarray:
        return self.frame[name].to_numpy()

    def column_meta(self, name: str) -> ColumnMeta:
        return self.meta.get(name, ColumnMeta())

    def role(self, name: str) -> str:
        return self.column_meta(name).role

    def columns_with(self, *roles: str) -> list[str]:
        return [c for c in self.frame.columns if self.role(c) in roles]

    def quantity(self, name: str) -> Quantity:
        m = self.meta.get(name)
        if m and m.quantity:
            q = m.quantity
            return q if q.name else Quantity(name, q.symbol, q.label, q.unit)
        return Quantity(name)

    def err_columns(self, name: str) -> tuple[str | None, str | None]:
        m = self.meta.get(name)
        if m and (m.err_lo or m.err_hi):
            return m.err_lo or m.err_hi, m.err_hi or m.err_lo
        if m and m.err:
            return m.err, m.err
        for c, cm in self.meta.items():
            if cm.role == "err" and cm.extra.get("of") == name and c in self.frame.columns:
                lo = cm.extra.get("lo") or c
                hi = cm.extra.get("hi") or c
                return lo, hi
        return None, None

    def err(self, name: str) -> tuple[np.ndarray, np.ndarray] | None:
        lo, hi = self.err_columns(name)
        if lo is None or lo not in self.frame.columns:
            return None
        hi = hi if hi in self.frame.columns else lo
        return self.col(lo).astype(float), self.col(hi).astype(float)

    def levels(self, name: str) -> list[Any]:
        return list(pd.unique(self.frame[name].dropna()))

    def select(self, **eq: Any) -> "Dataset":
        mask = np.ones(len(self.frame), dtype=bool)
        for k, v in eq.items():
            if k not in self.frame.columns:
                raise KeyError(f"dataset {self.name!r} has no column {k!r}")
            if isinstance(v, (list, tuple, set)):
                mask &= self.frame[k].isin(list(v)).to_numpy()
            else:
                mask &= (self.frame[k] == v).fillna(False).to_numpy(dtype=bool)
        return self.derive(self.frame[mask])

    def where(self, mask) -> "Dataset":
        if isinstance(mask, str):
            from .expr import evaluate_frame
            mask = evaluate_frame(mask, self.frame)
        return self.derive(self.frame[np.asarray(mask, dtype=bool)])

    def derive(self, frame: pd.DataFrame, name: str | None = None, meta: dict[str, ColumnMeta] | None = None,
               attrs: dict | None = None) -> "Dataset":
        base = dict(self.meta)
        if meta:
            base.update(meta)
        kept = {k: v for k, v in base.items() if k in frame.columns}
        out_attrs = dict(self.attrs)
        if attrs:
            out_attrs.update(attrs)
        return Dataset(name or self.name, frame.reset_index(drop=True), kept, out_attrs, self.source, self.digest)

    def with_column(self, name: str, values, meta: ColumnMeta | None = None) -> "Dataset":
        frame = self.frame.copy()
        frame[name] = values
        out = self.derive(frame)
        if meta is not None:
            out.meta[name] = coerce(name, meta)
        return out

    def with_meta(self, **columns: Any) -> "Dataset":
        out = self.derive(self.frame)
        for c, spec in columns.items():
            out.meta[c] = coerce(c, spec)
        return out

    def groups(self, by: str | list[str] | None) -> list[tuple[Any, "Dataset"]]:
        cols = [by] if isinstance(by, str) else list(by or [])
        cols = [c for c in cols if c in self.frame.columns]
        if not cols:
            return [(None, self)]
        if len(cols) == 1:
            return [(level, self.select(**{cols[0]: level})) for level in self.levels(cols[0])]
        out = []
        for keys, sub in self.frame.groupby(cols, sort=False, dropna=False):
            out.append((keys, self.derive(sub)))
        return out

    def series_column(self) -> str | None:
        for c, m in self.meta.items():
            if m.role == "series" and c in self.frame.columns:
                return c
        return "series" if "series" in self.frame.columns else None

    def describe_column(self, c: str) -> dict:
        s = self.frame[c]
        d = self.column_meta(c).as_dict()
        d["dtype"] = str(s.dtype)
        if self.meta.get(c) is not None and self.meta[c].quantity is not None:
            d["label"] = self.quantity(c).axis_label()
        if pd.api.types.is_bool_dtype(s):
            d["true"] = int(s.fillna(False).astype(bool).sum())
        elif pd.api.types.is_numeric_dtype(s):
            vals = s.to_numpy(dtype=float, na_value=np.nan)
            finite = vals[np.isfinite(vals)]
            if finite.size:
                d["min"] = jsonable(finite.min())
                d["max"] = jsonable(finite.max())
            nan = int(np.isnan(vals).sum())
            if nan:
                d["nan"] = nan
            uniq = np.unique(finite)
            if uniq.size <= 12 and len(s) > uniq.size:
                d["levels"] = [jsonable(v) for v in uniq]
        else:
            levels = self.levels(c)
            d["n_levels"] = len(levels)
            if len(levels) <= LEVELS_MAX:
                d["levels"] = [str(x) for x in levels]
        return d

    def describe(self) -> dict:
        cols = {c: self.describe_column(c) for c in self.frame.columns}
        return {"name": self.name, "rows": len(self.frame), "columns": cols, "attrs": jsonable(self.attrs),
                "source": str(self.source) if self.source else None, "digest": self.digest}


def jsonable(x: Any) -> Any:
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if isinstance(x, (set, frozenset)):
        return [jsonable(v) for v in sorted(x, key=str)]
    if isinstance(x, np.ndarray):
        return jsonable(x.tolist())
    if isinstance(x, np.generic):
        return jsonable(x.item())
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, (str, int, bool)) or x is None:
        return x
    if isinstance(x, Path):
        return str(x)
    if isinstance(x, (Quantity, ColumnMeta)):
        return x.as_dict()
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return jsonable(dataclasses.asdict(x))
    if isinstance(x, (pd.Series, pd.Index)):
        return jsonable(x.tolist())
    if isinstance(x, pd.DataFrame):
        return jsonable(x.to_dict("list"))
    if x is pd.NA or x is pd.NaT:
        return None
    return str(x)


def digest_bytes(*parts: bytes) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(hashlib.sha256(p).digest())
    return h.hexdigest()[:16]


def digest_file(path: Path) -> str:
    path = Path(path)
    side = sidecar(path)
    parts = [path.read_bytes()]
    if side.exists():
        parts.append(side.read_bytes())
    return digest_bytes(*parts)


def resolve_root(root: str | Path | None) -> Path:
    if root is not None:
        return Path(root)
    env = os.environ.get("FIGGLETON_DATA")
    if env:
        return Path(env)
    here = Path.cwd()
    for p in (here, *here.parents):
        if (p / "figs" / "project.figs").exists() or (p / "figs" / "figgleton.toml").exists():
            return p / "figs" / "data"
        if (p / "project.figs").exists():
            return p / "data" if p.name == "figs" else p / "figs" / "data"
    return here / DEFAULT_ROOT


def broadcast(data: dict) -> dict:
    arrays = {str(k): np.asarray(v) if not isinstance(v, (pd.Series, pd.Categorical)) else v for k, v in data.items()}
    lengths = {len(v) for v in arrays.values() if np.ndim(v) >= 1}
    if len(lengths) > 1:
        detail = ", ".join(f"{k}={len(v)}" for k, v in arrays.items() if np.ndim(v) >= 1)
        raise ValueError(f"columns have different lengths ({detail}); use melt() for n-d arrays")
    n = lengths.pop() if lengths else 1
    out = {}
    for k, v in arrays.items():
        if np.ndim(v) == 0:
            out[k] = np.repeat(np.asarray(v), n)
        elif np.ndim(v) > 1:
            raise ValueError(f"column {k!r} has shape {np.shape(v)}; use melt() to flatten labeled n-d arrays")
        else:
            out[k] = v
    return out


def to_frame(data: Any) -> pd.DataFrame:
    if isinstance(data, pd.DataFrame):
        frame = data.copy()
        if not isinstance(frame.index, pd.RangeIndex) or frame.index.start != 0 or frame.index.step != 1:
            frame = frame.reset_index(drop=True)
        frame.columns = [str(c) for c in frame.columns]
        return frame
    if isinstance(data, pd.Series):
        return to_frame(data.to_frame(data.name or "value"))
    if isinstance(data, np.ndarray) and data.dtype.names:
        return pd.DataFrame({n: data[n] for n in data.dtype.names})
    if isinstance(data, np.ndarray) and data.ndim == 1:
        return pd.DataFrame({"value": data})
    if isinstance(data, dict):
        return pd.DataFrame(broadcast(data))
    if isinstance(data, (list, tuple)):
        if not data:
            return pd.DataFrame()
        if all(isinstance(r, dict) for r in data):
            cols: list[str] = []
            for r in data:
                for k in r:
                    if str(k) not in cols:
                        cols.append(str(k))
            return pd.DataFrame([{str(k): v for k, v in r.items()} for r in data], columns=cols)
    raise TypeError("save() takes a DataFrame, a dict of equal-length arrays, a list of records, "
                    f"or a numpy structured array (got {type(data).__name__})")


def missing(v: Any) -> bool:
    if v is None or v is pd.NA:
        return True
    return isinstance(v, (float, np.floating)) and math.isnan(v)


def as_text(v: Any) -> Any:
    if missing(v):
        return None
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return str(v)


def clean(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    for c in frame.columns:
        s = frame[c]
        if isinstance(s.dtype, pd.CategoricalDtype):
            s = s.astype(object)
        if s.dtype == object or pd.api.types.is_string_dtype(s.dtype):
            vals = s.dropna()
            if len(vals) and all(isinstance(v, (bool, np.bool_)) for v in vals) and not s.isna().any():
                frame[c] = s.astype(bool)
            elif len(vals) and all(isinstance(v, (int, float, np.number)) and not isinstance(v, (bool, np.bool_))
                                   for v in vals):
                frame[c] = pd.to_numeric(s)
            else:
                frame[c] = s.map(as_text).astype("string")
        elif pd.api.types.is_datetime64_any_dtype(s.dtype):
            frame[c] = s.astype("string")
    return frame


def parquet_bytes(frame: pd.DataFrame) -> bytes:
    import pyarrow as pa
    import pyarrow.parquet as pq
    table = pa.Table.from_pandas(frame, preserve_index=False)
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="zstd", write_statistics=False)
    return buf.getvalue()


def sidecar_dict(name: str, meta: dict[str, ColumnMeta], attrs: dict | None, columns: list[str]) -> dict:
    return {"name": name, "columns": {c: meta[c].as_dict() for c in columns if c in meta},
            "order": list(columns), "attrs": jsonable(attrs or {})}


def write_if_changed(path: Path, data: bytes) -> None:
    if path.exists() and path.read_bytes() == data:
        return
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def save(name: str, data: Any, /, *, root: str | Path | None = None, attrs: dict | None = None,
         **columns: Any) -> Path:
    if not name or "/" in name or name.startswith("."):
        raise ValueError(f"bad dataset name {name!r}")
    if isinstance(data, Dataset):
        meta0 = dict(data.meta)
        attrs = {**data.attrs, **(attrs or {})}
        data = data.frame
    else:
        meta0 = {}
    frame = clean(to_frame(data))
    unknown = [c for c in columns if c not in frame.columns]
    if unknown:
        raise KeyError(f"save({name!r}): no column(s) {unknown} in data (columns: {list(frame.columns)})")
    meta = dict(meta0)
    meta.update({c: coerce(c, spec) for c, spec in columns.items()})
    for c, m in list(meta.items()):
        if m.role == "err":
            of = m.extra.get("of")
            if of and of not in frame.columns:
                raise KeyError(f"save({name!r}): err column {c!r} refers to missing column {of!r}")
    out_dir = resolve_root(root)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}.parquet"
    side = sidecar_dict(name, meta, attrs, list(frame.columns))
    write_if_changed(path, parquet_bytes(frame))
    write_if_changed(sidecar(path), (json.dumps(side, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    return path


def sidecar(path: str | Path) -> Path:
    path = Path(path)
    stem = path.name[: -len(path.suffix)] if path.suffix.lower() in FORMATS else path.name
    return path.with_name(stem + SUFFIX)


def read_side(path: str | Path) -> tuple[dict[str, ColumnMeta], dict]:
    side = sidecar(path)
    if not side.exists():
        return {}, {}
    try:
        d = json.loads(side.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"bad sidecar {side}: {e}") from None
    meta = {c: ColumnMeta.from_dict(c, m) for c, m in d.get("columns", {}).items()}
    return meta, d.get("attrs", {}) or {}


def infer_meta(frame: pd.DataFrame, meta: dict[str, ColumnMeta]) -> dict[str, ColumnMeta]:
    out = dict(meta)
    has_series = any(m.role == "series" for m in meta.values())
    for c in frame.columns:
        if c in out:
            continue
        s = frame[c]
        if c == "series" and not has_series:
            out[c] = ColumnMeta("series")
        elif pd.api.types.is_bool_dtype(s.dtype):
            out[c] = ColumnMeta("flag")
        elif not pd.api.types.is_numeric_dtype(s.dtype):
            out[c] = ColumnMeta("key")
    return out


def read_any(path: Path) -> pd.DataFrame:
    from .readers import read_frame
    return read_frame(path)


def find(name: str, root: str | Path) -> Path | None:
    root = Path(root)
    for ext in FORMATS:
        p = root / f"{name}{ext}"
        if p.exists():
            return p
    return None


def load(name: str, root: str | Path) -> Dataset:
    path = find(name, root)
    if path is None:
        raise FileNotFoundError(f"no dataset {name!r} in {root}")
    return load_path(path, name)


def load_path(path: str | Path, name: str | None = None) -> Dataset:
    from .readers import load_file
    return load_file(path, name)


def names(root: str | Path) -> list[str]:
    root = Path(root)
    if not root.exists():
        return []
    out = []
    for p in sorted(root.iterdir()):
        if p.name.endswith(SUFFIX) or p.name.startswith("."):
            continue
        if p.suffix.lower() in FORMATS:
            stem = p.name[: -len(p.suffix)]
            if stem not in out:
                out.append(stem)
    return out


def catalog(root: str | Path | None = None) -> dict[str, dict]:
    root = resolve_root(root)
    out = {}
    for n in names(root):
        try:
            out[n] = load(n, root).describe()
        except Exception as e:
            out[n] = {"name": n, "error": f"{type(e).__name__}: {e}"}
    return out
