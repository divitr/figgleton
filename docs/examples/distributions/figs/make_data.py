from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"
MINUS = "\u2212"


def components(rng):
    edges = np.linspace(0.0, 10.0, 41)
    centers = 0.5 * (edges[:-1] + edges[1:])
    rows = []
    # three overlapping components, histogrammed separately so they can stack
    for comp, (mu, sd, n) in {"a": (3.0, 1.0, 6000), "b": (5.5, 0.7, 3000), "c": (6.5, 1.8, 4000)}.items():
        counts, _ = np.histogram(rng.normal(mu, sd, n), edges)
        for x, c in zip(centers, counts):
            rows.append({"component": f"component {comp}", "x": x, "count": c})
    fig.save("components", pd.DataFrame(rows), root=DATA, component=fig.key(), x=("$x$", "value"),
             count=(None, "count per bin"))


def grid(rng):
    widths = ["8", "16", "32", "64", "128"]
    depths = ["1", "2", "4", "8", "16"]
    rows = []
    for i, d in enumerate(depths):
        for j, w in enumerate(widths):
            v = round(0.35 * np.tanh(0.55 * (j - i)) + float(rng.normal(0.0, 0.03)), 2) + 0.0
            # the text shown in each cell, and which cells need light text
            rows.append({"width": w, "depth": d, "row": i, "gain": v,
                         "cell_text": f"{v:+.2f}".replace("-", MINUS), "dark": abs(v) > 0.22})
    fig.save("grid", pd.DataFrame(rows), root=DATA, width=fig.key(), depth=fig.key(), row=fig.key(),
             gain=(None, "gain"), cell_text=fig.text(), dark=fig.flag())


def main():
    rng = np.random.default_rng(4)
    components(rng)
    grid(rng)


if __name__ == "__main__":
    main()
