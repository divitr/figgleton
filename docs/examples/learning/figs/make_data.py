from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"


def main():
    rng = np.random.default_rng(9)
    n = np.geomspace(1e2, 1e5, 10)
    rows, theory = [], []
    for task, floor, scale in (("easy", 2e-4, 0.6), ("hard", 2e-3, 3.0)):
        for est, power, jitter in (("model a", 0.95, 0.2), ("model b", 0.75, 0.3), ("baseline", 0.5, 0.25)):
            for seed in range(12):
                loss = floor + scale * n ** -power * np.exp(rng.normal(0.0, jitter, n.size))
                rows.append(pd.DataFrame({"task": task, "estimator": est, "seed": seed, "N": n, "loss": loss}))
        nf = np.geomspace(n[0], 1e4, 30)
        theory.append(pd.DataFrame({"task": task, "estimator": "rate", "N": nf, "loss": 1.2 * scale / nf}))
    seeds = fig.Dataset("seeds", pd.concat(rows), meta={})
    # median over seeds, with the min-max spread as a computed band
    curves = fig.transforms.median_range(seeds, over="seed", values="loss")
    frame = pd.concat([curves.frame, *theory])
    frame["task_label"] = frame["task"] + " task"
    fig.save("learning", frame, root=DATA, estimator=fig.series(), task=fig.key(), task_label=fig.text(),
             N=("$N$", "training set size"),
             loss=fig.ColumnMeta("value", fig.Quantity("loss", "$L$", "test loss"), err_lo="loss_err_lo",
                                 err_hi="loss_err_hi", extra={"spread": "median_range", "over": "seed"}),
             loss_err_lo=fig.err("loss"), loss_err_hi=fig.err("loss"), n=fig.text())


if __name__ == "__main__":
    main()
