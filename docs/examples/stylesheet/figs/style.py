import numpy as np

import figgleton as fig
from figgleton.diagram.glyphs import Extent

style = fig.stylesheet("example", base="2026.3")

# a named color (ink, tint) usable anywhere a color is
style.tokens(glow=("#33307A", "#E9E8F4"))

# a role of our own, used by the `fit` series in project.figs
style.role("fit", color="glow", ls="-", marker=None)

# real latex for text; drop this line if latex is not installed
style.fonts(engine="tex")


@style.glyph("lamp")
def lamp(g, rays=5, **_):
    ax = g.ax
    fig.ink.blob(ax, (0.0, 0.0), 0.3, color="glow", face="glow.tint")
    for a in np.linspace(30, 150, int(rays)):
        u = fig.ink.heading(a)
        fig.ink.line(ax, [tuple(u * 0.42), tuple(u * 0.75)], "glow", 0.9)
    return Extent(-0.8, 0.8, -0.35, 0.8, {"center": (0.0, 0.0)})
