from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"


def main():
    rng = np.random.default_rng(5)
    # a few samples sitting in the left dip; geometry draws them with `points ... from path`
    x = -1.1 + rng.normal(0.0, 0.25, 5)
    y = 0.25 * x ** 4 - 0.6 * x ** 2 + 0.5 + 0.05
    fig.save("path", pd.DataFrame({"x": x, "y": y}), root=DATA, x=("$x$", "position"), y=("$u$", "height"))


if __name__ == "__main__":
    main()
