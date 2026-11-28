from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"

# group, case, true scale of the effect
CASES = [
    ("low noise", "case 1", 1.0),
    ("low noise", "case 2", 2.5),
    ("low noise", "case 3", 4.0),
    ("high noise", "case 4", 1.0),
    ("high noise", "case 5", 2.5),
    ("high noise", "case 6", 4.0),
]


def signed(v, digits=3):
    # math mode, so the minus sign is right in both the pdf and the .tex
    return f"${v:+.{digits}f}$"


def main():
    rng = np.random.default_rng(10)
    rows = []
    for i, (group, case, scale) in enumerate(CASES):
        noise = 0.05 if group == "low noise" else 0.2
        # the same fit, repeated on fresh samples; the table reports its error
        v1 = scale * (1.03 + noise * rng.normal(0.0, 1.0, 200))
        v2 = scale * (1.0 + noise * rng.normal(0.0, 1.0, 200))
        b1, b2 = v1.mean() / scale - 1.0, v2.mean() / scale - 1.0
        rows.append({"order": i, "group": group, "case": case, "scale": f"{scale:.1f}",
                     "bias_v1": signed(b1), "bias_v2": signed(b2),
                     "width_v1": f"{v1.std() / scale:.3f}", "width_v2": f"{v2.std() / scale:.3f}",
                     "cover": f"{100 * np.mean(np.abs(v2 / scale - 1) < 2 * noise):.0f}%"})
    keys = ["case", "scale", "bias_v1", "bias_v2", "width_v1", "width_v2", "cover"]
    attrs = {"keys": keys,
             "columns": ["case", "scale $s$", "bias, v1", "bias, v2", "width, v1", "width, v2", "within $2\\sigma$"],
             "align": "lrrrrrr",
             "footer": ["Bias and width are relative to the true scale, from 200 repeats per case; "
                        "coverage is the share of v2 repeats within two noise widths."]}
    frame = pd.DataFrame(rows)
    fig.save("summary", frame, root=DATA, attrs=attrs, order=fig.key(), group=fig.key(),
             **{k: fig.text() for k in keys})


if __name__ == "__main__":
    main()
