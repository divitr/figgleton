from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"


def family():
    t = np.linspace(0.0, 10.0, 201)
    rows = []
    for k in range(1, 6):
        y = (1.0 - np.exp(-t / (0.6 * k))) * (0.4 + 0.15 * k)
        # the text drawn at the right end of each curve
        rows.append(pd.DataFrame({"k": f"$k={k}$", "t": t, "y": y, "end_label": f"$k={k}$"}))
    fig.save("family", pd.concat(rows), root=DATA, k=fig.series(), t=("$t$", "time", "s"),
             y=("$y$", "response"), end_label=fig.text())


def fit(rng):
    t = np.linspace(0.0, 10.0, 201)
    tm = np.linspace(0.4, 6.4, 9)
    err = 0.04 + 0.02 * rng.random(tm.size)
    truth = np.exp(-0.3 * tm) * np.cos(0.9 * tm) + 0.5
    frame = pd.concat([
        pd.DataFrame({"series": "v1", "t": t, "y": np.exp(-0.25 * t) * np.cos(0.8 * t) + 0.5, "y_err": 0.0}),
        pd.DataFrame({"series": "v2", "t": t, "y": np.exp(-0.3 * t) * np.cos(0.9 * t) + 0.5, "y_err": 0.0}),
        pd.DataFrame({"series": "measured", "t": tm, "y": truth + rng.normal(0.0, 1.0, tm.size) * err,
                      "y_err": err}),
    ])
    fig.save("fit", frame, root=DATA, series=fig.series(), t=("$t$", "time", "s"), y=("$y$", "signal"),
             y_err=fig.err("y"))


def main():
    rng = np.random.default_rng(12)
    family()
    fit(rng)


if __name__ == "__main__":
    main()
