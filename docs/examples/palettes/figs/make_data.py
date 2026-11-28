from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"


def main():
    rng = np.random.default_rng(14)
    t = np.linspace(0.0, 10.0, 101)
    tm = np.linspace(0.5, 9.5, 10)
    err = 0.03 + 0.02 * rng.random(tm.size)
    truth = np.exp(-0.3 * tm) + 0.2
    models = pd.concat([
        pd.DataFrame({"series": "prior", "t": t, "y": 1.1 * np.exp(-0.38 * t) + 0.16, "y_err": 0.0}),
        pd.DataFrame({"series": "ours", "t": t, "y": np.exp(-0.3 * t) + 0.2, "y_err": 0.0}),
        pd.DataFrame({"series": "measured", "t": tm, "y": truth + rng.normal(0.0, 1.0, tm.size) * err,
                      "y_err": err}),
    ])
    fig.save("models", models, root=DATA, series=fig.series(), t=("$t$", "time", "s"), y=("$y$", "signal"),
             y_err=fig.err("y"))
    x = np.linspace(0.0, 1.0, 61)
    family = pd.concat([pd.DataFrame({"k": f"$k={k}$", "x": x, "y": (0.25 + 0.2 * k) * (1.0 - np.exp(-(1.5 + k) * x)), "end_label": f"$k={k}$"})
                        for k in range(1, 5)])
    fig.save("family", family, root=DATA, k=fig.series(), x=("$x$", "load"), y=("$y$", "response"),
             end_label=fig.text())
    n = np.arange(1, 7)
    groups = pd.concat([pd.DataFrame({"group": g, "n": n, "level": base + 0.12 * n + rng.normal(0.0, 0.05, n.size),
                                      "end_label": g})
                        for g, base in (("group a", 0.1), ("group b", 0.35), ("group c", 0.6), ("group d", 0.85))])
    fig.save("groups", groups, root=DATA, group=fig.series(), n=("$n$", "round"), level=(None, "level"),
             end_label=fig.text())


if __name__ == "__main__":
    main()
