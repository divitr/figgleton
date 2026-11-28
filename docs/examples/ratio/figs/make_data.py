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
    ("case 4", "group 1", True),
    ("case 5", "group 2", False),
    ("case 6", "group 2", False),
    ("case 7", "group 2", True),
    ("case 8", "group 2", True),
]


def main():
    rng = np.random.default_rng(2)
    rows = []
    for i, (case, group, new) in enumerate(CASES):
        rel = float(rng.uniform(0.008, 0.03))
        for series, scale, bias in (("v1", 0.018, 0.012), ("v2", 0.012, 0.0)):
            if series == "v1" and new:
                continue
            r = 1.0 + bias + float(rng.normal(0.0, scale))
            if case == "case 7" and series == "v2":
                r = 1.081
            rows.append({"case": case, "group": group, "new": new, "order": i, "series": series, "ratio": r,
                         "ref_rel": rel, "flagged": case == "case 8"})
    fig.save("ratio", pd.DataFrame(rows), root=DATA, series=fig.series(), case=fig.text(), group=fig.key(),
             order=fig.key(), new=fig.flag("new in v2"), flagged=fig.flag("flagged"),
             ratio=(None, "model / observed"), ref_rel=(None, "observed relative error"))


if __name__ == "__main__":
    main()
