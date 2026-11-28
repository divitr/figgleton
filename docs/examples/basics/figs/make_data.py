from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"


def main():
    rng = np.random.default_rng(1)
    t = np.linspace(0.0, 10.0, 81)
    curves, points = [], []
    for sample, rate in (("a", 0.35), ("b", 0.6)):
        # two models of the same fall-off, slightly different shape
        for series, y in (("v1", 1.05 * np.exp(-0.85 * rate * t)),
                          ("v2", np.exp(-rate * t) + 0.02 * t)):
            curves.append(pd.DataFrame({"series": series, "sample": sample, "t": t, "signal": y}))
        tm = np.linspace(0.5, 9.5, 10)
        err = 0.03 + 0.02 * rng.random(tm.size)
        y = np.exp(-rate * tm) + 0.02 * tm + rng.normal(0.0, 1.0, tm.size) * err
        points.append(pd.DataFrame({"series": "measured", "sample": sample, "t": tm, "signal": y,
                                    "signal_err": err}))
    labels = {"a": "sample a", "b": "sample b"}
    curves = pd.concat(curves)
    points = pd.concat(points)
    curves["sample_label"] = curves["sample"].map(labels)
    points["sample_label"] = points["sample"].map(labels)
    # column meaning: (symbol, words, unit) for values, roles for the rest
    cols = dict(series=fig.series(), sample=fig.key(), sample_label=fig.text(),
                t=("$t$", "time", "s"), signal=("$y$", "signal"))
    fig.save("curves", curves, root=DATA, **cols)
    fig.save("measured", points, root=DATA, **cols, signal_err=fig.err("signal"))


if __name__ == "__main__":
    main()
