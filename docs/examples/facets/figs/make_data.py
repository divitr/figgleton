from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"

# case, group, new in v2 (no v1 value)
CASES = [
    ("case 1", "group 1", False),
    ("case 2", "group 1", False),
    ("case 3", "group 1", False),
    ("case 4", "group 2", False),
    ("case 5", "group 2", False),
    ("case 6", "group 2", False),
    ("case 7", "group 3", False),
    ("case 8", "group 3", True),
    ("case 9", "group 3", True),
]


def grid(rng):
    x = np.linspace(0.0, 1.0, 81)
    xm = np.linspace(0.05, 0.95, 10)
    curves, points = [], []
    for c, (cond, k) in enumerate((("a", 2.0), ("b", 3.5), ("c", 5.0))):
        for probe, amp in (("slow", 1.0), ("fast", 0.55)):
            def truth(u):
                return amp * (1.0 - np.exp(-k * u)) + 0.15 * u
            for series, y in (("v1", amp * (1.0 - np.exp(-0.8 * k * x))), ("v2", truth(x))):
                curves.append(pd.DataFrame({"series": series, "cond": cond, "probe": probe, "x": x, "y": y}))
            err = amp * (0.03 + 0.02 * rng.random(xm.size))
            points.append(pd.DataFrame({"series": "measured", "cond": cond, "probe": probe, "x": xm,
                                        "y": truth(xm) + rng.normal(0.0, 1.0, xm.size) * err, "y_err": err}))
    frame = pd.concat([*curves, *points])
    frame["cond_label"] = "condition " + frame["cond"]
    fig.save("grid", frame, root=DATA, series=fig.series(), cond=fig.key(), probe=fig.key(),
             cond_label=fig.text(), x=("$x$", "load"), y=("$y$", "response"), y_err=fig.err("y"))


def bench(rng):
    rows = []
    for i, (case, group, new) in enumerate(CASES):
        for metric, scale in (("mean", 0.015), ("width", 0.04)):
            rel = float(rng.uniform(0.6, 1.4)) * scale * 0.8
            for series, bias in (("v1", 1.2), ("v2", 0.0)):
                if series == "v1" and new:
                    continue
                r = 1.0 + bias * scale + float(rng.normal(0.0, scale))
                rows.append({"case": case, "group": group, "new": new, "order": i, "metric": metric,
                             "series": series, "ratio": r, "ref_rel": rel})
    fig.save("bench", pd.DataFrame(rows), root=DATA, series=fig.series(), case=fig.text(), group=fig.key(),
             order=fig.key(), metric=fig.key(), new=fig.flag("new in v2"), ratio=(None, "model / observed"),
             ref_rel=(None, "observed relative error"))


def main():
    rng = np.random.default_rng(8)
    grid(rng)
    bench(rng)


if __name__ == "__main__":
    main()
