from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

TEXT_FORMATS = (".txt", ".dat", ".tsv")
ARRAY_FORMATS = (".npz", ".npy", ".h5", ".hdf5")
CAPTURE = re.compile(r"^\{([A-Za-z_]\w*)\}$")


def decode(v: Any) -> Any:
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    if isinstance(v, np.ndarray) and v.dtype.kind == "S":
        return np.char.decode(v, "utf-8")
    if isinstance(v, np.ndarray) and v.dtype.kind == "O":
        return np.array([decode(x) for x in v.ravel()], dtype=object).reshape(v.shape)
    return v


def read_arrays(path: str | Path) -> dict[str, np.ndarray]:
    path = Path(path)
    s = path.suffix.lower()
    if s == ".npz":
        with np.load(path, allow_pickle=False) as z:
            return {k: decode(z[k]) for k in z.files}
    if s == ".npy":
        return {"value": decode(np.load(path, allow_pickle=False))}
    if s in (".h5", ".hdf5"):
        import h5py
        out: dict[str, np.ndarray] = {}

        def visit(name: str, obj: Any) -> None:
            if isinstance(obj, h5py.Dataset):
                out[name] = decode(np.asarray(obj[()]))
        with h5py.File(path, "r") as h:
            h.visititems(visit)
        return out
    raise ValueError(f"{path}: not an array file (expected one of {', '.join(ARRAY_FORMATS)})")


def scalar(v: Any) -> Any:
    v = decode(v)
    if isinstance(v, np.ndarray):
        v = v.item() if v.ndim == 0 else v.tolist()
    if isinstance(v, np.generic):
        v = v.item()
    return decode(v)


def file_attrs(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    s = path.suffix.lower()
    out: dict[str, Any] = {}
    if s == ".npz":
        for k, v in read_arrays(path).items():
            if np.ndim(v) == 0:
                out[k] = scalar(v)
    elif s in (".h5", ".hdf5"):
        import h5py
        with h5py.File(path, "r") as h:
            for k, v in h.attrs.items():
                out[k] = scalar(v)
        for k, v in read_arrays(path).items():
            if np.ndim(v) == 0:
                out[k] = scalar(v)
    elif s == ".json":
        d = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(d, dict) and "rows" in d:
            out = {k: v for k, v in d.items() if k != "rows" and not isinstance(v, (dict, list))}
    return out


def axis_coords(dims: Sequence[str], shape: Sequence[int], coords: dict[str, Any], name: str) -> list[np.ndarray]:
    out = []
    for i, (dim, n) in enumerate(zip(dims, shape)):
        c = coords.get(dim)
        c = np.arange(n) if c is None else np.asarray(decode(np.asarray(c)))
        if c.ndim != 1 or len(c) != n:
            raise ValueError(f"melt: array {name!r} axis {i} ({dim!r}) has length {n} but coords[{dim!r}] "
                             f"has length {len(c) if c.ndim == 1 else c.shape}")
        out.append(c)
    return out


def melt_one(name: str, arr: np.ndarray, dims: Sequence[str], coords: dict[str, Any]) -> pd.DataFrame:
    arr = np.asarray(arr)
    dims = tuple(dims)
    if arr.ndim != len(dims):
        raise ValueError(f"melt: array {name!r} has shape {arr.shape} ({arr.ndim} axes) but axes names "
                         f"{dims} ({len(dims)})")
    if len(set(dims)) != len(dims):
        raise ValueError(f"melt: repeated axis name in {dims}")
    cs = axis_coords(dims, arr.shape, coords, name)
    grids = np.meshgrid(*cs, indexing="ij") if cs else []
    data = {d: g.ravel() for d, g in zip(dims, grids)}
    data[name] = arr.ravel()
    return pd.DataFrame(data)


def melt(arrays: Any, axes: dict[str, Sequence[str]] | Sequence[str] | None = None,
         coords: dict[str, Any] | None = None, value: str = "value") -> pd.DataFrame:
    if isinstance(arrays, np.ndarray) or not isinstance(arrays, dict):
        arrays = {value: np.asarray(arrays)}
    coords = dict(coords or {})
    if axes is None:
        nd = {k: np.asarray(v) for k, v in arrays.items() if np.ndim(v) >= 1}
        axes = {k: tuple(f"dim{i}" for i in range(np.ndim(v))) for k, v in nd.items()}
    elif not isinstance(axes, dict):
        dims = tuple(axes)
        axes = {k: dims for k, v in arrays.items() if np.ndim(v) == len(dims) and k not in coords and k not in dims}
    missing = [k for k in axes if k not in arrays]
    if missing:
        raise KeyError(f"melt: no array(s) {missing}; have {sorted(arrays)}")
    for k, dims in axes.items():
        for d in dims:
            if d not in coords and d in arrays and np.ndim(arrays[d]) == 1 and d not in axes:
                coords[d] = arrays[d]
    groups: dict[tuple, list[str]] = {}
    for k, dims in axes.items():
        groups.setdefault(tuple(dims), []).append(k)
    frames = []
    for dims, keys in groups.items():
        frame = None
        for k in keys:
            part = melt_one(k, arrays[k], dims, coords)
            frame = part if frame is None else frame.assign(**{k: part[k].to_numpy()})
        frames.append((dims, frame))
    if not frames:
        raise ValueError("melt: nothing to melt")
    dims0, out = frames[0]
    seen = set(dims0)
    for dims, frame in frames[1:]:
        on = [d for d in dims if d in seen]
        if not on:
            raise ValueError(f"melt: arrays on axes {dims0} and {dims} share no axis; melt them separately")
        out = out.merge(frame, on=on, how="outer", sort=False)
        seen |= set(dims)
    return out.reset_index(drop=True)


def guess_axes(arrays: dict[str, np.ndarray]) -> tuple[dict[str, tuple[str, ...]], dict[str, np.ndarray]]:
    nd = {k: v for k, v in arrays.items() if np.ndim(v) >= 2}
    one = {k: v for k, v in arrays.items() if np.ndim(v) == 1}
    if not nd:
        return {}, {}
    shape = Counter(np.shape(v) for v in nd.values()).most_common(1)[0][0]
    keys = [k for k, v in nd.items() if np.shape(v) == shape]
    dims = []
    coords = {}
    for i, n in enumerate(shape):
        cands = [k for k, v in one.items() if len(v) == n and k not in dims]
        if len(cands) == 1 and sum(1 for m in shape if m == n) == 1:
            dims.append(cands[0])
            coords[cands[0]] = one[cands[0]]
        else:
            dims.append(f"dim{i}")
    return {k: tuple(dims) for k in keys}, coords


def arrays_frame(arrays: dict[str, np.ndarray], axes: Any = None, coords: dict | None = None) -> pd.DataFrame:
    arrays = {k: v for k, v in arrays.items() if np.ndim(v) >= 1}
    if axes is not None:
        return melt(arrays, axes, coords)
    if any(np.ndim(v) >= 2 for v in arrays.values()):
        ax, cs = guess_axes(arrays)
        cs.update(coords or {})
        return melt(arrays, ax, cs)
    if not arrays:
        return pd.DataFrame()
    lengths = Counter(len(v) for v in arrays.values())
    n = max(lengths, key=lambda m: (lengths[m], m))
    return pd.DataFrame({k: v for k, v in arrays.items() if len(v) == n})


def numeric_token(t: str) -> bool:
    try:
        float(t)
        return True
    except ValueError:
        return False


def read_text_table(path: Path, columns: Sequence[str] | None = None) -> pd.DataFrame:
    first = ""
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip() and not line.lstrip().startswith("#"):
                first = line
                break
    sep = "\t" if path.suffix.lower() == ".tsv" else r"\s+"
    header = None if all(numeric_token(t) for t in first.split()) else 0
    frame = pd.read_csv(path, sep=sep, comment="#", header=header)
    if columns is not None:
        if len(columns) != frame.shape[1]:
            raise ValueError(f"{path}: {frame.shape[1]} columns but {len(columns)} names given")
        frame.columns = list(columns)
    elif header is None:
        frame.columns = [f"c{i}" for i in range(frame.shape[1])]
    return frame


def json_frame(d: Any, path: Path | str = "<json>") -> pd.DataFrame:
    from .store import to_frame
    if isinstance(d, dict) and "rows" in d:
        d = d["rows"]
    try:
        return to_frame(d)
    except (TypeError, ValueError) as e:
        raise ValueError(f"{path}: JSON is not a table ({e}); pass records='a.b.*' to pick a list of records") \
            from None


def read_frame(path: str | Path, *, axes: Any = None, coords: dict | None = None, records: Any = None,
               explode: Any = None, columns: Sequence[str] | None = None) -> pd.DataFrame:
    path = Path(path)
    s = path.suffix.lower()
    if not path.exists():
        raise FileNotFoundError(str(path))
    if s == ".parquet":
        frame = pd.read_parquet(path)
    elif s == ".csv":
        frame = pd.read_csv(path)
    elif s in TEXT_FORMATS:
        frame = read_text_table(path, columns)
        columns = None
    elif s == ".json":
        d = json.loads(path.read_text(encoding="utf-8"))
        if records is not None:
            frame = pd.DataFrame(records_list(d, records, explode))
        else:
            frame = json_frame(d, path)
    elif s in ARRAY_FORMATS:
        frame = arrays_frame(read_arrays(path), axes, coords)
    else:
        raise ValueError(f"unsupported data file {path} (known: .parquet .csv .json .npz .npy .h5 .txt .dat .tsv)")
    if columns is not None:
        keep = [c for c in columns if c in frame.columns]
        frame = frame[keep]
    return frame


def segments(path: Any) -> list[str]:
    if path is None or path == "":
        return []
    if isinstance(path, (list, tuple)):
        return [str(p) for p in path]
    path = str(path)
    return [p for p in (path.split("/") if "/" in path else path.split(".")) if p != ""]


def is_scalar(v: Any) -> bool:
    return not isinstance(v, (dict, list, tuple))


def flatten(d: dict, prefix: str = "", sep: str = "_") -> tuple[dict, dict]:
    flat: dict[str, Any] = {}
    lists: dict[str, list] = {}
    for k, v in d.items():
        key = f"{prefix}{sep}{k}" if prefix else str(k)
        if isinstance(v, dict):
            f, l = flatten(v, key, sep)
            flat.update(f)
            lists.update(l)
        elif isinstance(v, (list, tuple)):
            if all(is_scalar(x) for x in v):
                lists[key] = list(v)
        else:
            flat[key] = v
    return flat, lists


def leaf_rows(node: Any, ctx: dict, explode: Any, index: str, sep: str) -> list[dict]:
    if isinstance(node, (list, tuple)):
        if all(isinstance(x, dict) for x in node):
            return [r for x in node for r in leaf_rows(x, ctx, explode, index, sep)]
        if all(is_scalar(x) for x in node):
            return [{**ctx, index: i, "value": x} for i, x in enumerate(node)]
        return [r for i, x in enumerate(node) for r in leaf_rows(x, {**ctx, index: i}, explode, index, sep)]
    if not isinstance(node, dict):
        return [{**ctx, "value": node}]
    flat, lists = flatten(node, sep=sep)
    base = {**ctx, **flat}
    if explode is False or not lists:
        return [base]
    if explode is None or explode is True:
        counts = Counter(len(v) for v in lists.values())
        n = max(counts, key=lambda m: (counts[m], m))
        cols = [k for k, v in lists.items() if len(v) == n]
    else:
        cols = [explode] if isinstance(explode, str) else list(explode)
        cols = [c for c in cols if c in lists]
        if not cols:
            return [base]
        n = len(lists[cols[0]])
        bad = [c for c in cols if len(lists[c]) != n]
        if bad:
            raise ValueError(f"records: cannot explode {cols} together; lengths differ "
                             f"({', '.join(f'{c}={len(lists[c])}' for c in cols)})")
    return [{**base, index: i, **{c: lists[c][i] for c in cols}} for i in range(n)]


def walk(node: Any, segs: list[str], ctx: dict, where: str, explode: Any, index: str, sep: str) -> list[dict]:
    if not segs:
        return leaf_rows(node, ctx, explode, index, sep)
    seg, rest = segs[0], segs[1:]
    m = CAPTURE.match(seg)
    if seg == "*" or m:
        cap = m.group(1) if m else None
        out = []
        if isinstance(node, dict):
            local = dict(ctx)
            local.update({str(k): v for k, v in node.items() if is_scalar(v) and str(k) != cap})
            for k, v in node.items():
                if is_scalar(v):
                    continue
                nctx = dict(local)
                if cap:
                    nctx[cap] = k
                out.extend(walk(v, rest, nctx, f"{where}.{k}", explode, index, sep))
        elif isinstance(node, (list, tuple)):
            for i, v in enumerate(node):
                nctx = dict(ctx)
                if cap:
                    nctx[cap] = i
                out.extend(walk(v, rest, nctx, f"{where}[{i}]", explode, index, sep))
        else:
            raise KeyError(f"records: {where} is a {type(node).__name__}, cannot iterate with {seg!r}")
        return out
    if isinstance(node, dict):
        if seg not in node:
            raise KeyError(f"records: {where} has no key {seg!r} (keys: {', '.join(map(str, list(node)[:20]))})")
        return walk(node[seg], rest, ctx, f"{where}.{seg}", explode, index, sep)
    if isinstance(node, (list, tuple)) and seg.lstrip("-").isdigit():
        return walk(node[int(seg)], rest, ctx, f"{where}[{seg}]", explode, index, sep)
    raise KeyError(f"records: cannot take {seg!r} from {where} ({type(node).__name__})")


def records_list(obj: Any, path: Any = None, explode: Any = None, index: str = "i", sep: str = "_") -> list[dict]:
    return walk(obj, segments(path), {}, "$", explode, index, sep)


def records(obj: Any, path: Any = None, explode: Any = None, index: str = "i", sep: str = "_") -> pd.DataFrame:
    if isinstance(obj, (str, Path)) and Path(obj).suffix.lower() == ".json":
        obj = json.loads(Path(obj).read_text(encoding="utf-8"))
    from .store import to_frame
    rows = records_list(obj, path, explode, index, sep)
    return to_frame(rows) if rows else pd.DataFrame()


def load_file(path: str | Path, name: str | None = None, *, axes: Any = None, coords: dict | None = None,
              records: Any = None, explode: Any = None, columns: Sequence[str] | None = None, **meta: Any):
    from .meta import coerce
    from .store import Dataset, clean, digest_file, infer_meta, read_side
    path = Path(path)
    frame = clean(read_frame(path, axes=axes, coords=coords, records=records, explode=explode, columns=columns))
    side, attrs = read_side(path)
    cm = {k: v for k, v in side.items() if k in frame.columns}
    for c, spec in meta.items():
        if c not in frame.columns:
            raise KeyError(f"{path.name}: no column {c!r} (columns: {list(frame.columns)})")
        cm[c] = coerce(c, spec)
    attrs = {**file_attrs(path), **attrs}
    stem = path.name[: -len(path.suffix)] if path.suffix else path.name
    return Dataset(name or stem, frame, infer_meta(frame, cm), attrs, path, digest_file(path))
