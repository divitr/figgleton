from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"


def main():
    rng = np.random.default_rng(11)
    # a jittered 4 x 4 grid, so no two points sit on each other
    gx, gy = np.meshgrid(np.linspace(-0.5, 0.5, 4), np.linspace(-0.12, 0.48, 4))
    x = gx.ravel() + rng.uniform(-0.1, 0.1, gx.size)
    y = gy.ravel() + rng.uniform(-0.06, 0.06, gy.size)
    # each point drifts to the nearer center
    cloud = pd.DataFrame({"x": x, "y": y, "cluster": np.where(x < 0, "a", "b")})
    fig.save("flow_cloud", cloud, root=DATA, x=("$x$", "position"), y=("$y$", "height"), cluster=fig.key())
    counts, _ = np.histogram(rng.normal(0.0, 1.0, 2000), np.linspace(-2.4, 2.4, 9))
    fig.save("flow_counts", pd.DataFrame({"bin": np.arange(counts.size), "count": counts}), root=DATA,
             bin=fig.key(), count=(None, "count"))


if __name__ == "__main__":
    main()
