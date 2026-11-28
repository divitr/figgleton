from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from typing import Any, Literal

Role = Literal["value", "key", "series", "err", "flag", "text"]


@dataclass(frozen=True)
class Quantity:
    name: str
    symbol: str | None = None
    label: str | None = None
    unit: str | None = None

    def axis_label(self, symbol: bool = True) -> str:
        parts = []
        if self.label:
            parts.append(self.label)
        if symbol and self.symbol:
            parts.append(self.symbol)
        if not parts:
            parts.append(self.name)
        out = " ".join(parts)
        if self.unit:
            out += f" ({self.unit})"
        return out

    def merged(self, other: "Quantity | None") -> "Quantity":
        if other is None:
            return self
        return Quantity(self.name, other.symbol or self.symbol, other.label or self.label, other.unit or self.unit)

    def as_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass(frozen=True)
class ColumnMeta:
    role: Role = "value"
    quantity: Quantity | None = None
    err: str | None = None
    err_lo: str | None = None
    err_hi: str | None = None
    flag_label: str | None = None
    family: str | None = None
    extra: dict = field(default_factory=dict, hash=False, compare=False)

    def as_dict(self) -> dict:
        out: dict[str, Any] = {"role": self.role}
        if self.quantity:
            out["quantity"] = self.quantity.as_dict()
        for k in ("err", "err_lo", "err_hi", "flag_label", "family"):
            v = getattr(self, k)
            if v is not None:
                out[k] = v
        if self.extra:
            out["extra"] = dict(self.extra)
        return out

    @staticmethod
    def from_dict(name: str, d: dict) -> "ColumnMeta":
        q = d.get("quantity")
        quantity = Quantity(name, q.get("symbol"), q.get("label"), q.get("unit")) if q else None
        return ColumnMeta(d.get("role", "value"), quantity, d.get("err"), d.get("err_lo"), d.get("err_hi"),
                          d.get("flag_label"), d.get("family"), d.get("extra", {}))

    def with_quantity(self, q: Quantity | None) -> "ColumnMeta":
        if q is None:
            return self
        base = self.quantity or Quantity(q.name)
        return replace(self, quantity=base.merged(q))


def err(of: str, lo: str | None = None, hi: str | None = None) -> ColumnMeta:
    return ColumnMeta("err", extra={"of": of, "lo": lo, "hi": hi})


def family(name: str | None = None, label: str | None = None) -> ColumnMeta:
    return ColumnMeta("key", Quantity(name or "", label=label) if label else None, family=name or "family")


def flag(label: str | None = None) -> ColumnMeta:
    return ColumnMeta("flag", flag_label=label)


def series() -> ColumnMeta:
    return ColumnMeta("series")


def key(label: str | None = None) -> ColumnMeta:
    return ColumnMeta("key", Quantity("", label=label) if label else None)


def text() -> ColumnMeta:
    return ColumnMeta("text")


def coerce(name: str, spec: Any) -> ColumnMeta:
    if isinstance(spec, ColumnMeta):
        if spec.quantity is not None and not spec.quantity.name:
            return replace(spec, quantity=replace(spec.quantity, name=name))
        return spec
    if isinstance(spec, Quantity):
        return ColumnMeta("value", replace(spec, name=spec.name or name))
    if isinstance(spec, str):
        if spec.startswith("$"):
            return ColumnMeta("value", Quantity(name, symbol=spec))
        return ColumnMeta("value", Quantity(name, label=spec))
    if isinstance(spec, tuple):
        sym = lab = unit = None
        for part in spec:
            if part is None:
                continue
            if part.startswith("$") and sym is None:
                sym = part
            elif part.startswith("(") and part.endswith(")"):
                unit = part[1:-1]
            elif lab is None:
                lab = part
            else:
                unit = part
        return ColumnMeta("value", Quantity(name, sym, lab, unit))
    if isinstance(spec, dict):
        return ColumnMeta.from_dict(name, spec)
    raise TypeError(f"cannot describe column {name!r} with {spec!r}")
