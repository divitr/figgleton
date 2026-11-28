from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"


def bump(x, at, width, height):
    return height * np.exp(-0.5 * ((x - at) / width) ** 2)


def trace(x, shift, narrow):
    return 0.2 + 0.9 * np.exp(-x / 6.0) + bump(x, 2.6, 0.5, 0.5) + bump(x, 5.0, 0.06 * narrow, 0.32)


def main():
    rng = np.random.default_rng(13)
    x = np.linspace(0.0, 10.0, 2001)
    xm = np.linspace(0.3, 8.9, 44)
    err = 0.025 + 0.01 * rng.random(xm.size)
    truth = trace(xm, 0.0, 1.0)
    frame = pd.concat([
        pd.DataFrame({"series": "v1", "x": x, "y": trace(x, 0.0, 1.6) - 0.16 * x / 10.0, "y_err": 0.0}),
        pd.DataFrame({"series": "v2", "x": x, "y": trace(x, 0.0, 1.0), "y_err": 0.0}),
        pd.DataFrame({"series": "measured", "x": xm, "y": truth + rng.normal(0.0, 1.0, xm.size) * err,
                      "y_err": err}),
    ])
    fig.save("trace", frame, root=DATA, series=fig.series(), x=("$t$", "time", "s"),
             y=("$y$", "signal"), y_err=fig.err("y"))


if __name__ == "__main__":
    main()
