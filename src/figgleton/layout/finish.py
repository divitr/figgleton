from __future__ import annotations

from matplotlib.lines import Line2D

LETTER_CORNERS = {"upper left": (0.025, 0.965, "left", "top"), "upper right": (0.975, 0.965, "right", "top"),
                  "lower left": (0.025, 0.035, "left", "bottom"), "lower right": (0.975, 0.035, "right", "bottom")}


def handle_for(entry):
    m = entry.handle.mark
    form = entry.handle.form
    if form == "line":
        return Line2D([], [], **m.line_kw())
    if form == "linepoint":
        kw = m.line_kw()
        kw.update(marker=m.marker or "o", ms=m.ms, mfc=m.mfc or m.color, mec=m.mec or m.color, mew=m.mew)
        return Line2D([], [], **kw)
    return Line2D([], [], **m.point_kw())


def legend_row(fctx):
    entries = [e for e, _ in fctx.legends if e.scope == "figure"]
    if not entries:
        return None
    figure = fctx.figure
    entries.sort(key=lambda e: e.order)
    handles = [handle_for(e) for e in entries]
    labels = [e.label for e in entries]
    leg = figure.legend(handles, labels, loc="lower left", bbox_to_anchor=(0.1, 0.9), ncol=len(handles),
                        frameon=False, fontsize=fctx.theme.size("legend"), labelcolor=fctx.theme.color("muted"))
    return leg


def letters(fctx):
    if fctx.theme.medium != "paper" or len(fctx.panels) < 2:
        return
    for i, pc in enumerate(fctx.panels):
        x, y, ha, va = LETTER_CORNERS["upper left"]
        pc.ax.text(x, y, f"({chr(97 + i)})", transform=pc.ax.transAxes, ha=ha, va=va,
                   fontsize=fctx.theme.size("letter"), zorder=10)


def notes(fctx):
    for pc in fctx.panels:
        for note in pc.notes:
            corner = note.corner or "lower right"
            x, y, ha, va = LETTER_CORNERS[corner]
            text = "\n".join(t for t, _ in note.lines)
            pc.ax.text(x, y, text, transform=pc.ax.transAxes, ha=ha, va=va, fontsize=fctx.theme.size("note"),
                       color=fctx.theme.color("muted"))


def finish(fctx):
    notes(fctx)
    letters(fctx)
    legend_row(fctx)
