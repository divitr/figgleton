import numpy as np
from matplotlib.patches import Rectangle

import figgleton as fig

style = fig.stylesheet("flow", base="2026.3")

# one (ink, tint) pair per stage; the stage name picks its colors
style.tokens(sample=("#2E4A7A", "#E6ECF5"), drift=("#7A2E5E", "#F4E6EF"), merge=("#2E6B4F", "#E3F1EA"),
             count=("#8A5A14", "#F6ECDC"))

DOT = 0.045
CENTERS = {"a": (-0.42, -0.32), "b": (0.42, -0.32)}


def dots(g, xy):
    for p in xy:
        g.blob(p, DOT)


@style.stage("sample")
def sample(g):
    c = g.frame("cloud")
    xy = g.o + c[["x", "y"]].to_numpy()
    dots(g, xy)
    g.label((g.o[0], -0.62), f"$n$ = {len(c)}", va="center")


@style.stage("drift")
def drift(g):
    c = g.frame("cloud")
    for w in CENTERS.values():
        fig.ink.blob(g.ax, tuple(g.o + np.array(w)), 0.12, color=g.tint, face=g.tint, z=1)
    for _, r in c.iterrows():
        a = g.o + np.array([r["x"], r["y"]])
        w = g.o + np.array(CENTERS[r["cluster"]])
        if np.linalg.norm(w - a) > 0.2:
            b = a + 0.45 * (w - a)
            fig.ink.arrow(g.ax, tuple(a), tuple(b), g.ink, lw=0.6, head=(2.4, 0.9), shrink=(2.0, 0.0))
        g.blob(a, DOT * 0.75)
    g.label((g.o[0], -0.62), "toward two centers", va="center")


@style.stage("merge")
def merge(g):
    c = g.frame("cloud")
    small = []
    for k, (x, y) in CENTERS.items():
        n = int((c["cluster"] == k).sum())
        p = g.o + np.array([x * 0.9, 0.18])
        r = 0.07 + 0.025 * np.sqrt(n)
        g.blob(p, r)
        g.label((p[0], p[1] + r + 0.04), str(n), va="bottom")
        small.append((p, r))
    big = g.o + np.array([0.0, -0.38])
    rb = 0.07 + 0.025 * np.sqrt(len(c))
    for p, r in small:
        u = (big - p) / np.linalg.norm(big - p)
        fig.ink.arrow(g.ax, tuple(p + u * r), tuple(big - u * rb), g.ink, lw=0.8, head=(3.0, 1.1), shrink=(1.0, 1.5))
    g.blob(big, rb)
    g.label(big, str(len(c)))


@style.stage("count")
def count(g):
    h = g.frame("counts")
    w = 1.3 / len(h)
    top = h["count"].max()
    x0 = g.o[0] - 0.65
    base = g.o[1] - 0.42
    for i, (_, r) in enumerate(h.iterrows()):
        height = 0.8 * r["count"] / top
        g.ax.add_patch(Rectangle((x0 + i * w, base), w * 0.86, height, facecolor=g.tint, edgecolor=g.ink,
                                 lw=0.7, zorder=5))
    fig.ink.line(g.ax, [(x0 - 0.05, base), (x0 + 1.35, base)], g.ink, 0.8)
    g.label((g.o[0], -0.62), "per bin", va="center")
