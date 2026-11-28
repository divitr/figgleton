from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

from ..spec import values as V
from ..spec.ast import Field, PanelSpec
from ..style.scope import Layered
from ..types import Span

if TYPE_CHECKING:
    from ..context import FigureContext, PanelContext
    from ..data.store import Dataset
    from ..plan import FigurePlan, PanelPlan


@dataclass(frozen=True)
class FieldSpec:
    name: str
    parse: Callable[[Field], Any] = V.text
    default: Any = None
    keyed: bool = False
    media: bool = True
    multi: bool = False


@dataclass(frozen=True)
class Needs:
    aspect: float | None = None
    equal: bool = False
    header_levels: int = 0
    top_axis: bool = False
    projection: str | None = None
    canvas: bool = False
    stack: bool = False
    height: float | None = None


COMMON = (
    FieldSpec("data", V.items),
    FieldSpec("by"),
    FieldSpec("color"),
    FieldSpec("marker"),
    FieldSpec("cols"),
    FieldSpec("rows"),
    FieldSpec("when"),
    FieldSpec("xlim", V.span_range, keyed=True),
    FieldSpec("ylim", V.span_range, keyed=True),
    FieldSpec("xticks", V.items, keyed=True),
    FieldSpec("yticks", V.items, keyed=True),
    FieldSpec("xstep", V.number, keyed=True),
    FieldSpec("ystep", V.number, keyed=True),
    FieldSpec("xfmt", keyed=True),
    FieldSpec("yfmt", keyed=True),
    FieldSpec("xlabel", keyed=True),
    FieldSpec("ylabel", keyed=True),
    FieldSpec("letter"),
    FieldSpec("letters"),
    FieldSpec("note", multi=True),
    FieldSpec("key"),
    FieldSpec("legend"),
    FieldSpec("emphasize", V.items),
    FieldSpec("mute", V.items),
    FieldSpec("hollow"),
    FieldSpec("open"),
    FieldSpec("label", multi=True),
    FieldSpec("annotate", multi=True),
    FieldSpec("glyph", multi=True),
    FieldSpec("reference", multi=True),
    FieldSpec("band", multi=True),
    FieldSpec("span", multi=True),
    FieldSpec("header"),
    FieldSpec("top-axis"),
    FieldSpec("top-title"),
    FieldSpec("order", V.items),
    FieldSpec("where"),
    FieldSpec("x"),
    FieldSpec("y"),
    FieldSpec("transform"),
    FieldSpec("color!", keyed=True),
    FieldSpec("ls!", keyed=True),
    FieldSpec("lw!", V.number, keyed=True),
    FieldSpec("ms!", V.number, keyed=True),
    FieldSpec("cap!", V.number, keyed=True),
    FieldSpec("elw!", V.number, keyed=True),
    FieldSpec("marker!", keyed=True),
    FieldSpec("alpha!", V.number, keyed=True),
    FieldSpec("mew!", V.number, keyed=True),
    FieldSpec("ecolor!", keyed=True),
    FieldSpec("mec!", keyed=True),
    FieldSpec("mfc!", keyed=True),
    FieldSpec("draw", keyed=True),
    FieldSpec("spread"),
    FieldSpec("series-label"),
    FieldSpec("labels", keyed=True),
    FieldSpec("second"),
    FieldSpec("frame"),
    FieldSpec("xminor", keyed=True),
    FieldSpec("yminor", keyed=True),
    FieldSpec("title"),
)

FLAGS = {"logx", "logy", "loglog", "log", "nolegend", "noletter", "square", "equal", "stacked", "step",
         "nolabels", "markers", "nomarkers", "fill", "rotate"}


class Kind:
    name: str = ""
    aliases: dict[str, dict] = {}
    fields: tuple[FieldSpec, ...] = ()
    statements: bool = False

    def field_specs(self) -> dict[str, FieldSpec]:
        out = {f.name: f for f in COMMON}
        out.update({f.name: f for f in self.fields})
        return out

    def head(self, raw: str, span: Span) -> dict[str, Any]:
        return parse_arrow_head(raw)

    def expand(self, panel: PanelSpec, options: dict, data: dict[str, "Dataset"]) -> list[dict[str, Any]]:
        return [{}]

    def needs(self, plan: "PanelPlan") -> Needs:
        return Needs()

    def draw(self, ctx: "PanelContext") -> None:
        raise NotImplementedError

    def extras(self, plan: "FigurePlan") -> list[tuple[str, Callable[["FigureContext"], None]]]:
        return []


def parse_arrow_head(raw: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    parts = V.split_top(raw, ",") if raw else []
    words = [p for p in parts if p]
    text = raw.strip()
    if "->" in text:
        left, right = text.split("->", 1)
        lw = [p.strip() for p in V.split_top(left, ",") if p.strip()]
        rw = [p.strip() for p in V.split_top(right, ",") if p.strip()]
        flags = [w for w in rw if w in FLAGS]
        ys = [w for w in rw if w not in FLAGS]
        if len(lw) >= 2:
            out["category"] = lw[0]
            out["x"] = lw[-1]
        elif lw:
            out["x"] = lw[0]
        out["y"] = ys
        for f in flags:
            out[f] = True
        return out
    flags = [w for w in words if w in FLAGS]
    rest = [w for w in words if w not in FLAGS]
    if len(rest) == 1:
        out["x"] = rest[0]
    elif len(rest) >= 2:
        out["category"] = rest[0]
        out["y"] = rest[1:]
    for f in flags:
        out[f] = True
    return out


REGISTRY: Layered = Layered("kinds")
ALIASES: Layered = Layered("aliases")


def register(kind: Kind) -> Kind:
    REGISTRY[kind.name] = kind
    for alias, defaults in kind.aliases.items():
        ALIASES[alias] = (kind.name, defaults)
    return kind


def lookup(name: str) -> tuple[Kind | None, dict]:
    if name in REGISTRY:
        return REGISTRY[name], {}
    if name in ALIASES:
        base, defaults = ALIASES[name]
        return REGISTRY.get(base), dict(defaults)
    return None, {}


def names() -> list[str]:
    return sorted(set(REGISTRY) | set(ALIASES))
