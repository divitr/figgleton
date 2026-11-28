from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"


def model(t, rate, floor):
    return floor + (1.0 - floor) * np.exp(-rate * t)


def main():
    rng = np.random.default_rng(7)
    t = np.linspace(0.0, 12.0, 121)
    tm = np.linspace(0.6, 11.4, 13)
    truth = model(tm, 0.42, 0.3)
    err = truth * (0.02 + 0.015 * rng.random(tm.size))
    y = truth + rng.normal(0.0, 1.0, tm.size) * err
    curves, ratio = [], []
    for series, rate, tail in (("v1", 0.52, 0.27), ("v2", 0.42, 0.3)):
        # eight seeds per model; the band is their spread
        seeds = np.array([model(t, rate * (1 + 0.1 * rng.normal()), tail) for _ in range(8)])
        mid = np.median(seeds, axis=0)
        curves.append(pd.DataFrame({"series": series, "t": t, "signal": mid,
                                    "signal_lo": mid - seeds.min(axis=0), "signal_hi": seeds.max(axis=0) - mid}))
        at = model(tm, rate, tail)
        ratio.append(pd.DataFrame({"series": series, "t": tm, "ratio": at / y, "ratio_err": at * err / y ** 2}))
    measured = pd.DataFrame({"series": "measured", "t": tm, "signal": y, "signal_lo": err, "signal_hi": err})
    tq = ("$t$", "time", "s")
    yq = ("$y$", "signal")
    fig.save("curves", pd.concat([*curves, measured]), root=DATA, series=fig.series(), t=tq,
             signal=fig.ColumnMeta("value", fig.Quantity("signal", "$y$", "signal"), err_lo="signal_lo",
                                   err_hi="signal_hi"),
             signal_lo=fig.err("signal"), signal_hi=fig.err("signal"))
    fig.save("ratio", pd.concat(ratio), root=DATA, series=fig.series(), t=tq, ratio=(None, "model / measured"),
             ratio_err=fig.err("ratio"))


if __name__ == "__main__":
    main()
