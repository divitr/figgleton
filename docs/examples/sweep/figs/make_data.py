from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"


def main():
    rng = np.random.default_rng(3)
    x = np.geomspace(0.01, 0.1, 6)
    fine = np.geomspace(x[0], x[-1], 40)
    rows, theory = [], []
    for k in range(1, 6):
        p = 1.0 + 0.12 * k
        scale = 10 ** (1.0 + 0.35 * k)
        pred = scale * (x / x[0]) ** (-p)
        obs = pred * np.exp(rng.normal(0.0, 0.06, x.size))
        spread = np.abs(rng.normal(0.3, 0.06, x.size))
        for j in range(x.size):
            # the first point of each line sets its scale, so it is held out of the test
            y = pred[j] if j == 0 else obs[j]
            rows.append({"k": f"$k={k}$", "x": x[j], "predicted": pred[j], "y": y, "held_out": j == 0,
                         "y_lo": y * spread[j] * 0.8, "y_hi": y * spread[j]})
        for xf in fine:
            theory.append({"k": f"$k={k}$", "x": xf, "predicted": scale * (xf / x[0]) ** (-p)})
    xq = ("$x$", "control parameter")
    pq = ("$y$", "predicted response")
    fig.save("sweep", pd.DataFrame(rows), root=DATA, k=fig.series(), x=xq, predicted=pq,
             y=fig.ColumnMeta("value", fig.Quantity("y", "$y$", "response"), err_lo="y_lo", err_hi="y_hi"),
             y_lo=fig.err("y"), y_hi=fig.err("y"), held_out=fig.flag("held out"))
    fig.save("sweep_theory", pd.DataFrame(theory), root=DATA, k=fig.series(), x=xq, predicted=pq)


if __name__ == "__main__":
    main()
