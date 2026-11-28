from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"


def main():
    rng = np.random.default_rng(6)
    x = np.linspace(0.5, 9.5, 12)
    err = 0.05 + 0.03 * rng.random(x.size)
    y = 1.0 - np.exp(-x / 3.0) + rng.normal(0.0, 1.0, x.size) * err
    xf = np.linspace(0.0, 10.0, 101)
    frame = pd.concat([
        pd.DataFrame({"series": "measured", "x": x, "y": y, "y_err": err}),
        pd.DataFrame({"series": "fit", "x": xf, "y": 1.0 - np.exp(-xf / 3.0), "y_err": 0.0}),
    ])
    fig.save("glow", frame, root=DATA, series=fig.series(), x=("$x$", "distance", "cm"),
             y=("$y$", "brightness"), y_err=fig.err("y"))


if __name__ == "__main__":
    main()
