from __future__ import annotations

from typing import Any, Callable, Sequence

import numpy as np
from matplotlib import patheffects
from matplotlib.artist import Artist
from matplotlib.colors import is_color_like
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Circle, PathPatch, Rectangle
from matplotlib.path import Path
from matplotlib.text import Text
from matplotlib.textpath import text_to_path
from matplotlib.transforms import Affine2D, Bbox, IdentityTransform, ScaledTranslation, Transform, offset_copy

from ..style import tokens

PT = 1.0 / 72.0
LW = 0.8
HEAD = (4.2, 2.0)
SMALL = 7.2
TEXT = "#3A3A3A"
GRAY = "#8A8A8A"
GHOST = "#B8B8B8"
SEP = "#BDBDBD"
ALIAS = {"deexcite": "deexcitation", "de-excitation": "deexcitation"}
ANCHOR = {"tip": 0.0, "center": 0.5, "base": 1.0}


def set_theme(ax, theme) -> Any:
    ax._ink_theme = theme
    return ax


def theme_of(ax) -> Any:
    return getattr(ax, "_ink_theme", None)


def is_dark(theme) -> bool:
    return bool(getattr(theme, "dark", False))


def settled() -> set:
    from ..style import dark
    out = {c.upper() for c in dark.DARK.values()} | {c.upper() for c in dark.CATEGORICAL}
    for n in tokens.STAGES:
        out |= {c.upper() for c in dark.stage(n)}
    for n in tokens.MODES:
        out.add(dark.mode(n).upper())
    out.add(dark.PAPER.upper())
    return out


SETTLED: set = set()
SCOPED: dict[int, set] = {}


def scoped_settled() -> set:
    from ..style.scope import active
    sheet = active()
    if sheet is None:
        return set()
    key = id(sheet)
    if key not in SCOPED:
        from ..style import dark
        from ..style.scope import defined
        extra = {dark.color(n).upper() for n in tokens.COLORS if defined("colors", n)}
        SCOPED[key] = settled() | extra
    return SCOPED[key]


def tone(theme, c: Any) -> Any:
    if not is_dark(theme) or not isinstance(c, str) or not c.startswith("#") or not is_color_like(c):
        return c
    import colorsys
    from matplotlib.colors import to_hex, to_rgb
    if not SETTLED:
        SETTLED.update(settled())
    if c.upper() in SETTLED or c.upper() in scoped_settled():
        return c
    h, light, sat = colorsys.rgb_to_hls(*to_rgb(c))
    if sat < 0.12 or (light > 0.93 and sat < 0.5):
        out = colorsys.hls_to_rgb(h, 0.1 + (1.0 - light) * 0.82, sat * 0.4)
    elif light > 0.8:
        out = colorsys.hls_to_rgb(h, 0.12 + (1.0 - light) * 0.6, sat * 0.35)
    elif light < 0.45:
        out = colorsys.hls_to_rgb(h, 1.0 - light * 0.75, min(1.0, sat * 0.75))
    else:
        return c
    r = to_hex(out).upper()
    SETTLED.add(r)
    return r


def paint(ax, token: Any) -> Any:
    theme = theme_of(ax) if ax is not None else None
    if isinstance(token, str) and token.startswith("#"):
        return tone(theme, token)
    if not isinstance(token, str) or token == "none":
        return token
    name, _, part = token.partition(".")
    name = ALIAS.get(name, name)
    if name in tokens.MODES:
        if is_dark(theme):
            return tone(theme, tokens.MODE_EDGES[name]) if part == "edge" else theme.mode(name)
        return tokens.MODE_EDGES[name] if part == "edge" else tokens.MODES[name]
    if name in tokens.STAGES:
        if part == "tint":
            return theme.stage(name)[1] if is_dark(theme) else tokens.STAGES[name][1]
        if theme is not None:
            c = theme.color(name)
            if is_color_like(c):
                return c
        return tokens.STAGES[name][0]
    if theme is not None:
        c = theme.color(token)
        if is_color_like(c):
            return c
    if token in tokens.COLORS:
        return tokens.COLORS[token]
    return token


def frame(ax, coords: Any = "data") -> Transform:
    if isinstance(coords, Transform):
        return coords
    if coords == "data":
        return ax.transData
    if coords == "axes":
        return ax.transAxes
    if coords == "figure":
        return ax.figure.transFigure
    if coords == "points":
        return Affine2D().scale(PT) + ax.figure.dpi_scale_trans + ScaledTranslation(0.0, 0.0, ax.transAxes)
    if coords == "display":
        return IdentityTransform()
    raise ValueError(f"unknown coords {coords!r}")


def unit(v) -> np.ndarray:
    v = np.asarray(v, float)
    n = float(np.hypot(*v))
    return v / n if n > 0 else np.array([1.0, 0.0])


def perp(u) -> np.ndarray:
    return np.array([-u[1], u[0]])


def arclen(P: np.ndarray) -> np.ndarray:
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(P, axis=0).T))])


def point_at(P: np.ndarray, S: np.ndarray, s: float) -> np.ndarray:
    return np.array([np.interp(s, S, P[:, 0]), np.interp(s, S, P[:, 1])])


def cut(P: np.ndarray, a: float = 0.0, b: float = 0.0) -> np.ndarray:
    S = arclen(P)
    L = S[-1]
    if a <= 0 and b <= 0:
        return P
    a, b = max(a, 0.0), max(b, 0.0)
    if a + b >= L:
        m = point_at(P, S, 0.5 * L)
        return np.vstack([m, m])
    keep = (S > a) & (S < L - b)
    return np.vstack([point_at(P, S, a), P[keep], point_at(P, S, L - b)])


def bend(pa, pb, rad: float = 0.0, n: int = 72) -> np.ndarray:
    pa, pb = np.asarray(pa, float), np.asarray(pb, float)
    if rad == 0:
        return np.vstack([pa, pb])
    d = pb - pa
    c = 0.5 * (pa + pb) + rad * np.array([d[1], -d[0]])
    t = np.linspace(0.0, 1.0, n)[:, None]
    return (1 - t) ** 2 * pa + 2 * (1 - t) * t * c + t ** 2 * pb


def open_path(P: np.ndarray) -> Path:
    return Path(np.asarray(P, float))


def closed_path(P: np.ndarray) -> Path:
    P = np.asarray(P, float)
    codes = [Path.MOVETO] + [Path.LINETO] * (len(P) - 1) + [Path.CLOSEPOLY]
    return Path(np.vstack([P, P[:1]]), codes)


def multi_path(parts: Sequence[np.ndarray]) -> Path:
    verts, codes = [], []
    for P in parts:
        verts.append(np.asarray(P, float))
        codes += [Path.MOVETO] + [Path.LINETO] * (len(P) - 1)
    return Path(np.vstack(verts), codes)


def triangle(tip, u, s: float, head=HEAD) -> np.ndarray:
    L, W = head[0] * s, head[1] * s
    base = np.asarray(tip, float) - u * L
    n = perp(u) * W
    return np.array([tip, base + n, base - n])


class Ink(PathPatch):
    def __init__(self, ax, build: Callable[[float], Path], **kw: Any) -> None:
        super().__init__(Path(np.zeros((2, 2))), transform=IdentityTransform(), **kw)
        self._ink_ax = ax
        self._build = build

    def get_path(self) -> Path:
        return self._build(self._ink_ax.figure.dpi * PT)


def in_scene(ax) -> bool:
    return getattr(ax, "_ink_scene", None) is not None


def note_data(ax, pts: Any, coords: Any) -> None:
    if coords == "data" and in_scene(ax) and pts is not None:
        P = np.atleast_2d(np.asarray(pts, float))
        ax.update_datalim(P)


def stroke(ax, build: Callable[[float], Path], color: Any = "ink", lw: float = LW, fill: bool = False,
           face: Any = None, z: float = 4, ls: Any = "-", cap: str = "butt", join: str = "round",
           clip: bool = False, alpha: float | None = None) -> Ink:
    c = paint(ax, color)
    fc = paint(ax, face) if face is not None else (c if fill else "none")
    a = Ink(ax, build, facecolor=fc, edgecolor=c, fill=fill or face is not None, linewidth=lw, linestyle=ls,
            capstyle=cap, joinstyle=join, zorder=z, alpha=alpha)
    ax.add_artist(a)
    a.set_clip_on(clip)
    return a


def direction(T: Transform, at, d) -> np.ndarray:
    if np.isscalar(d):
        r = np.radians(float(d))
        return np.array([np.cos(r), np.sin(r)])
    at = np.asarray(at, float)
    pts = T.transform(np.vstack([at, at + np.asarray(d, float)]))
    return unit(pts[1] - pts[0])


def line(ax, pts, color: Any = "ink", lw: float = LW, ls: Any = "-", coords: Any = "data", z: float = 4,
         cap: str = "butt", clip: bool = False, alpha: float | None = None) -> list:
    T = frame(ax, coords)
    P = np.asarray(pts, float)
    note_data(ax, P, coords)
    return [stroke(ax, lambda s: open_path(T.transform(P)), color, lw, z=z, ls=ls, cap=cap, clip=clip, alpha=alpha)]


def arrowhead(ax, at, toward, color: Any = "ink", head=HEAD, anchor: str = "tip", lw: float = 0.3,
              coords: Any = "data", z: float = 5, clip: bool = False) -> list:
    T = frame(ax, coords)
    note_data(ax, at, coords)

    def build(s: float) -> Path:
        p = T.transform(np.atleast_2d(np.asarray(at, float)))[0]
        u = direction(T, at, toward)
        tip = p + u * head[0] * s * ANCHOR[anchor]
        return closed_path(triangle(tip, u, s, head))
    return [stroke(ax, build, color, lw, fill=True, z=z, join="miter", clip=clip)]


def arrow(ax, a, b, color: Any = "ink", lw: float = 0.9, head=HEAD, rad: float = 0.0, ls: Any = "-",
          both: bool = False, shrink=(0.0, 0.0), coords: Any = "data", z: float = 5, head_lw: float = 0.3,
          clip: bool = False, alpha: float | None = None) -> list:
    T = frame(ax, coords)
    note_data(ax, [a, b], coords)

    def track(s: float) -> np.ndarray:
        P = bend(T.transform(np.atleast_2d(np.asarray(a, float)))[0], T.transform(np.atleast_2d(np.asarray(b, float)))[0], rad)
        return cut(P, shrink[0] * s, shrink[1] * s)

    def shaft(s: float) -> Path:
        h = head[0] * s * 0.8
        return open_path(cut(track(s), h if both else 0.0, h))

    def tip(rev: bool) -> Callable[[float], Path]:
        def build(s: float) -> Path:
            P = track(s)
            P = P[::-1] if rev else P
            S = arclen(P)
            u = unit(P[-1] - point_at(P, S, max(S[-1] - head[0] * s, 0.0)))
            return closed_path(triangle(P[-1], u, s, head))
        return build
    out = [stroke(ax, shaft, color, lw, z=z, ls=ls, clip=clip, alpha=alpha),
           stroke(ax, tip(False), color, head_lw, fill=True, z=z + 0.1, join="miter", clip=clip, alpha=alpha)]
    if both:
        out.append(stroke(ax, tip(True), color, head_lw, fill=True, z=z + 0.1, join="miter", clip=clip, alpha=alpha))
    return out


def fermion(ax, a, b, color: Any = "ink", lw: float = LW, head=(2.8, 1.1), at: float = 0.55, coords: Any = "data",
            z: float = 4, clip: bool = False) -> list:
    T = frame(ax, coords)
    note_data(ax, [a, b], coords)

    def ends() -> tuple[np.ndarray, np.ndarray]:
        P = T.transform(np.asarray([a, b], float))
        return P[0], P[1]

    def shaft(s: float) -> Path:
        pa, pb = ends()
        return open_path(np.vstack([pa, pb]))

    def mark(s: float) -> Path:
        pa, pb = ends()
        u = unit(pb - pa)
        return closed_path(triangle(pa + at * (pb - pa) + u * head[0] * s * 0.5, u, s, head))
    return [stroke(ax, shaft, color, lw, z=z, clip=clip),
            stroke(ax, mark, color, 0.3, fill=True, z=z + 1, join="miter", clip=clip)]


def wave(pa, pb, s: float, amp: float, wavelength: float, waves: int | None, taper: float | None,
         head_len: float, n: int = 40) -> np.ndarray:
    d = pb - pa
    L = float(np.hypot(*d))
    u = unit(d)
    nv = perp(u)
    body = max(L - head_len * s, 1e-9)
    k = waves or max(2, int(round(body / (wavelength * s))))
    t = np.linspace(0.0, body, n * k + 1)
    env = np.sin(np.pi * np.clip(t / body, 0, 1)) ** taper if taper else 1.0
    y = amp * s * env * np.sin(2 * np.pi * k * t / body)
    return pa[None, :] + t[:, None] * u[None, :] + y[:, None] * nv[None, :]


def photon(ax, a, b, color: Any = "ink", lw: float = LW, amp: float = 1.2, wavelength: float = 3.2,
           waves: int | None = None, taper: float | None = None, head=None, coords: Any = "data", z: float = 3,
           clip: bool = False, alpha: float | None = None) -> list:
    T = frame(ax, coords)
    note_data(ax, [a, b], coords)
    hl = head[0] if head else 0.0

    def ends() -> tuple[np.ndarray, np.ndarray]:
        P = T.transform(np.asarray([a, b], float))
        return P[0], P[1]

    def body(s: float) -> Path:
        pa, pb = ends()
        return open_path(wave(pa, pb, s, amp, wavelength, waves, taper, hl))

    out = [stroke(ax, body, color, lw, z=z, cap="round", clip=clip, alpha=alpha)]
    if head:
        def tip(s: float) -> Path:
            pa, pb = ends()
            return closed_path(triangle(pb, unit(pb - pa), s, head))
        out.append(stroke(ax, tip, color, 0.3, fill=True, z=z + 0.1, join="miter", clip=clip, alpha=alpha))
    return out


def kick(ax, a, b, color: Any = "#C8372D", lw: float = 1.0, amp: float = 1.8, wavelength: float = 4.5,
         head=(5.0, 2.2), taper: float = 0.3, **kw: Any) -> list:
    return photon(ax, a, b, color, lw, amp, wavelength, None, taper, head, **kw)


def doubleline(ax, a, b, color: Any = "ink", lw: float = 0.64, gap: float = 1.03, head=(3.65, 1.82), at: float = 0.55,
               coords: Any = "data", z: float = 3, clip: bool = False) -> list:
    T = frame(ax, coords)
    note_data(ax, [a, b], coords)

    def ends() -> tuple[np.ndarray, np.ndarray]:
        P = T.transform(np.asarray([a, b], float))
        return P[0], P[1]

    def rails(s: float) -> Path:
        pa, pb = ends()
        n = perp(unit(pb - pa)) * gap * s
        return multi_path([np.vstack([pa + n, pb + n]), np.vstack([pa - n, pb - n])])

    def mark(s: float) -> Path:
        pa, pb = ends()
        u = unit(pb - pa)
        return closed_path(triangle(pa + at * (pb - pa) + u * head[0] * s * 0.5, u, s, head))
    return [stroke(ax, rails, color, lw, z=z, clip=clip),
            stroke(ax, mark, color, 0.3, fill=True, z=z + 1, join="miter", clip=clip)]


def blob(ax, c, r: float | None = None, r_pt: float | None = None, color: Any = "ink", face: Any = "paper",
         lw: float = LW, coords: Any = "data", z: float = 6, clip: bool = False, alpha: float | None = None) -> list:
    T = frame(ax, coords)
    if r_pt is not None:
        note_data(ax, c, coords)

        def build(s: float) -> Path:
            p = T.transform(np.atleast_2d(np.asarray(c, float)))[0]
            P = Path.circle(p, r_pt * s)
            return P
        return [stroke(ax, build, color, lw, face=face, z=z, clip=clip, alpha=alpha)]
    patch = Circle(tuple(c), r, facecolor=paint(ax, face), edgecolor=paint(ax, color), linewidth=lw, zorder=z,
                   transform=T, alpha=alpha)
    if coords == "data":
        ax.add_patch(patch)
    else:
        ax.add_artist(patch)
    patch.set_clip_on(clip)
    return [patch]


def text_frame(ax, coords: Any, dx: float, dy: float) -> Transform:
    T = frame(ax, coords)
    if dx or dy:
        T = offset_copy(T, ax.figure, dx, dy, units="points")
    return T


def label(ax, xy, s: str, color: Any = "ink", size: float = SMALL, dx: float = 0.0, dy: float = 0.0,
          coords: Any = "data", z: float = 8, ha: str = "center", va: str = "center", **kw: Any) -> list:
    note_data(ax, xy, coords)
    t = ax.text(xy[0], xy[1], s, transform=text_frame(ax, coords, dx, dy), color=paint(ax, color), fontsize=size,
                ha=ha, va=va, zorder=z, **kw)
    return [t]


def stamp(ax, xy, s: str, color: Any = "ink", size: float = 7.0, prefix: str = r"$t$ = ", **kw: Any) -> list:
    kw.setdefault("ha", "left")
    return label(ax, xy, prefix + s, color, size, **kw)


def align(u) -> tuple[str, str]:
    ha = "left" if u[0] > 0.4 else "right" if u[0] < -0.4 else "center"
    va = "bottom" if u[1] > 0.4 else "top" if u[1] < -0.4 else "center"
    return ha, va


def end_label(ax, tip, toward, s: str, color: Any = "ink", size: float = SMALL, gap: float = 2.6,
              coords: Any = "data", **kw: Any) -> list:
    u = direction(frame(ax, coords), tip, toward)
    ha, va = align(u)
    return label(ax, tip, s, color, size, dx=u[0] * gap, dy=u[1] * gap, coords=coords, ha=ha, va=va, **kw)


def halo_text(ax, xy, s: str, color: Any = "ink", size: float = SMALL, halo: Any = "paper", halo_pt: float = 1.6,
              box: bool = False, **kw: Any) -> list:
    if box:
        out = label(ax, xy, s, color, size, **kw)
        out[0].set_bbox({"facecolor": paint(ax, halo), "edgecolor": "none", "pad": halo_pt, "alpha": 0.92})
        return out
    under = label(ax, xy, s, color, size, **kw)
    t = under[0]
    t.set_path_effects([patheffects.Stroke(linewidth=2 * halo_pt, foreground=paint(ax, halo))])
    t.set_zorder(t.get_zorder() - 0.01)
    t.set_gid("halo")
    out = label(ax, xy, s, color, size, **kw)
    return [*out, t]


def tokens_of(text: str) -> list[str]:
    out, k = [], 0
    while k < len(text):
        if text[k] == "$" and "$" in text[k + 1:]:
            e = text.index("$", k + 1)
            out.append(text[k:e + 1])
            k = e + 1
        else:
            out.append(text[k])
            k += 1
    return out


class CurvedText(Artist):
    def __init__(self, ax, path: Any, text: str, coords: Any = "data", at: float = 0.5, x: float | None = None,
                 align: str = "center", offset: float = 0.0, size: float = SMALL, color: Any = "ink",
                 upright: bool = True, z: float = 8, **kw: Any) -> None:
        super().__init__()
        self._ink_ax = ax
        self._curve = path
        self._coords = coords
        self._at = at
        self._x = x
        self._align = align
        self._offset = offset
        self._size = size
        self._upright = upright
        self.tokens = tokens_of(text)
        self.glyphs = [Text(0, 0, t, fontsize=size, color=paint(ax, color), ha="center", va="center",
                            rotation_mode="anchor", transform=IdentityTransform(), **kw)
                       for t in self.tokens if t != " "]
        self.set_zorder(z)

    def set_figure(self, figure) -> None:
        super().set_figure(figure)
        for g in self.glyphs:
            g.set_figure(figure)

    def points(self) -> np.ndarray:
        if callable(self._curve):
            xs = np.linspace(*self._ink_ax.get_xlim(), 2000)
            return np.column_stack([xs, self._curve(xs)])
        return np.asarray(self._curve, float)

    def width(self, renderer, tok: str) -> float:
        prop = FontProperties(size=self._size)
        scale = self._ink_ax.figure.dpi * PT

        def w(t: str) -> float:
            math = t.startswith("$") and t.endswith("$") and len(t) > 1
            return text_to_path.get_text_width_height_descent(t, prop, ismath=math)[0] * scale
        if tok == " ":
            return w("a a") - w("aa")
        return w(tok)

    def layout(self, renderer) -> None:
        pts = self.points()
        D = frame(self._ink_ax, self._coords).transform(pts)
        S = arclen(D)
        if self._x is not None:
            xs = pts[:, 0]
            if xs[-1] < xs[0]:
                s0 = float(np.interp(self._x, xs[::-1], S[::-1]))
            else:
                s0 = float(np.interp(self._x, xs, S))
        else:
            s0 = self._at * S[-1]
        off = self._offset
        if self._upright and D[-1, 0] < D[0, 0]:
            D = D[::-1]
            S = S[-1] - S[::-1]
            s0 = S[-1] - s0
            off = -off
        ws = [self.width(renderer, t) for t in self.tokens]
        total = sum(ws)
        cursor = s0 - {"center": 0.5, "right": 1.0, "left": 0.0}[self._align] * total
        scale = self._ink_ax.figure.dpi * PT
        gi = 0
        for tok, w in zip(self.tokens, ws):
            sc = cursor + w / 2
            cursor += w
            if tok == " ":
                continue
            k = int(np.clip(np.searchsorted(S, sc), 1, len(S) - 1))
            d = D[k] - D[k - 1]
            u = unit(d)
            frac = (sc - S[k - 1]) / max(S[k] - S[k - 1], 1e-9)
            pos = D[k - 1] + frac * d + perp(u) * off * scale
            g = self.glyphs[gi]
            gi += 1
            g.set_position((pos[0], pos[1]))
            g.set_rotation(np.degrees(np.arctan2(u[1], u[0])))

    def draw(self, renderer) -> None:
        if not self.get_visible():
            return
        self.layout(renderer)
        for g in self.glyphs:
            g.draw(renderer)

    def get_window_extent(self, renderer=None) -> Bbox:
        if renderer is None:
            renderer = self._ink_ax.figure._get_renderer()
        self.layout(renderer)
        boxes = [g.get_window_extent(renderer) for g in self.glyphs]
        return Bbox.union(boxes) if boxes else Bbox.null()


def curved_text(ax, path: Any, text: str, coords: Any = "data", at: float = 0.5, x: float | None = None,
                align: str = "center", offset: float = 0.0, size: float = SMALL, color: Any = "ink",
                upright: bool = True, z: float = 8, **kw: Any) -> list:
    ct = CurvedText(ax, path, text, coords, at, x, align, offset, size, color, upright, z, **kw)
    ax.add_artist(ct)
    ct.set_clip_on(False)
    return [ct]


def box(ax, center, w: float, h: float, color: Any = "ink", face: Any = None, lw: float = 0.7, ghost: bool = False,
        ls: Any = None, name: str | None = None, life: str | None = None, size: float = 8.5, life_size: float = 7.0,
        text: Any = TEXT, life_color: Any = GRAY, name_dy: float = 4.2, life_dy: float = -5.4,
        coords: Any = "data", z: float = 2) -> list:
    cx, cy = center
    edge = GHOST if ghost else color
    fc = "paper" if ghost or face is None else face
    style = ls if ls is not None else ((0, (2.5, 1.5)) if ghost else "-")
    rect = Rectangle((cx - w / 2, cy - h / 2), w, h, facecolor=paint(ax, fc), edgecolor=paint(ax, edge), linewidth=lw,
                     linestyle=style, zorder=z, transform=frame(ax, coords))
    if coords == "data":
        ax.add_patch(rect)
    else:
        ax.add_artist(rect)
    rect.set_clip_on(False)
    out: list = [rect]
    tc, lc = (GHOST, GHOST) if ghost else (text, life_color)
    if name is not None:
        out += label(ax, center, name, tc, size, dy=name_dy if life else 0.0, coords=coords, z=z + 1)
    if life is not None:
        out += label(ax, center, life, lc, life_size, dy=life_dy if name else 0.0, coords=coords, z=z + 1)
    return out


def ghost_box(ax, center, w: float, h: float, **kw: Any) -> list:
    return box(ax, center, w, h, ghost=True, **kw)


def split_box(ax, center, w: float, h: float, rows: Sequence[tuple[str, str]], color: Any = "ink", face: Any = None,
              lw: float = 0.7, divider_lw: float = 0.6, size: float = 8.0, life_size: float = 7.0, text: Any = TEXT,
              life_color: Any = GRAY, name_dx: float = -2.0, life_dx: float = 0.6, coords: Any = "data",
              z: float = 2) -> list:
    cx, cy = center
    out = box(ax, center, w, h, color, face, lw, coords=coords, z=z)
    n = len(rows)
    for i in range(1, n):
        y = cy + h / 2 - i * h / n
        out += line(ax, [(cx - w / 2, y), (cx + w / 2, y)], color, divider_lw, coords=coords, z=z + 1)
    for i, (name, life) in enumerate(rows):
        y = cy + h / 2 - (i + 0.5) * h / n
        out += label(ax, (cx, y), name, text, size, dx=name_dx, coords=coords, ha="right", z=z + 1)
        out += label(ax, (cx, y), life, life_color, life_size, dx=life_dx, coords=coords, ha="left", z=z + 1)
    return out


def fan(m: int, outward: float, avoid: Sequence[float] = (), half: float = 125.0, sep: float = 30.0) -> list[float]:
    if m <= 0:
        return []

    def gap(a: float, b: float) -> float:
        return abs((a - b + 180.0) % 360.0 - 180.0)
    grid = outward + np.arange(-half, half + 0.1, 1.0)
    ok = [float(a) for a in grid if all(gap(a, v) > sep for v in avoid)] or [float(a) for a in grid]
    return [ok[int(round((i + 0.5) * len(ok) / m - 0.5))] for i in range(m)]


def heading(angle: float) -> np.ndarray:
    r = np.radians(angle)
    return np.array([np.cos(r), np.sin(r)])


def separator(ax, at, length: float = 8.6, color: Any = SEP, lw: float = 0.7, head=(2.6, 1.0), angle: float = 0.0,
              coords: Any = "data", z: float = 1) -> list:
    T = frame(ax, coords)
    note_data(ax, at, coords)
    u = heading(angle)

    def ends(s: float) -> tuple[np.ndarray, np.ndarray]:
        p = T.transform(np.atleast_2d(np.asarray(at, float)))[0]
        return p - u * length * s * 0.5, p + u * length * s * 0.5

    def shaft(s: float) -> Path:
        pa, pb = ends(s)
        return open_path(np.vstack([pa, pb - u * head[0] * s * 0.8]))

    def tip(s: float) -> Path:
        return closed_path(triangle(ends(s)[1], u, s, head))
    return [stroke(ax, shaft, color, lw, z=z), stroke(ax, tip, color, 0.3, fill=True, z=z, join="miter")]


def dot(ax, xy, size: float = 3.2, color: Any = "ink", coords: Any = "data", z: float = 6, edge: Any = None,
        mew: float = 0.0) -> list:
    return blob(ax, xy, r_pt=size / 2, color=edge if edge is not None else color, face=color, lw=mew,
                coords=coords, z=z)


__all__ = [
    "PT", "LW", "HEAD", "SMALL", "TEXT", "GRAY", "GHOST", "SEP", "Ink", "CurvedText", "set_theme", "theme_of",
    "paint", "frame", "unit", "perp", "heading", "line", "arrowhead", "arrow", "fermion", "photon", "kick",
    "doubleline", "blob", "dot", "label", "stamp", "end_label", "halo_text", "curved_text", "tokens_of", "box",
    "ghost_box", "split_box", "fan", "separator", "stroke", "wave",
]
