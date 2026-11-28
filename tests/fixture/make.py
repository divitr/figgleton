from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

ROOT = Path(__file__).parent / "figs" / "data"


def main() -> None:
    e = np.linspace(0.0, 14.0, 15)
    rows = []
    for series, k in (("v3.0", 0.135), ("v2.0.2", 0.15)):
        for x in e:
            rows.append({"series": series, "En": x, "nubar": 2.41 + k * x, "err": 0.0})
    rng = np.random.default_rng(0)
    for x in e[::2]:
        rows.append({"series": "Data 2020", "En": x, "nubar": 2.41 + 0.135 * x + rng.normal(0, 0.03), "err": 0.03})
    frame = pd.DataFrame(rows)
    fig.save("nubar", frame, root=ROOT, series=fig.series(), En=("$E_n$", "incident neutron energy", "MeV"),
             nubar=("$\\bar\\nu$", "mean multiplicity"), err=fig.err("nubar"))


if __name__ == "__main__":
    main()
