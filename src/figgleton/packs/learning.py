from __future__ import annotations

from figgleton.stylesheet import stylesheet

style = stylesheet("learning")
style.tokens(early="#9DC3E6", late="#0B3C6E", seed="#9A9AA0")
style.role("seed", color="seed", ls="-", marker=None, z=1.5, lw=0.7, alpha=0.35)
style.role("mean", color="ours", ls="-", marker=None, z=4.0)
style.role("baseline", color="prior", ls="--", marker=None, z=3.0)
style.series("seed*", role="seed")

SEED_BAND = 0.18
RAMP = ("early", "late")

__all__ = ["SEED_BAND", "RAMP"]
