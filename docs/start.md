# getting started

figgleton turns tidy data + a few lines of spec into figures for paper, slides, and web, in a house or custom defined style.

```
your script --fig.save--> figs/data/   (numbers + description of each col)
figs/project.figs  (what to show)     --> figs/out/{paper,slides,web}/
figs/style.py      (optional look)
```

## projects

```
myproject/figs/
  project.figs     every figure, one block each
  figgleton.toml   data dir, output names, scripts the studio can run
  style.py         optional: project colors, glyphs, kinds
  make_data.py     your script(s) that call fig.save
  data/            written by fig.save
  out/             generated, never edit
```

`fig init .` autogenerates this skeleton.

## data

one row per point, a `series` column for which model/measurement it is, and a description of each column:

```python
import figgleton as fig
fig.save("decay", df,
    t=("$t$", "time", "s"),
    y=("$y$", "signal"),
    y_err=fig.err("y"),
    series=fig.series(),
    outlier=fig.flag("outlier"))
```

wording that depends on the data (which points get a note, the note text) goes in a string column; the spec just says to draw it.

## spec

```
style: 2026.2
venues: paper = article(margin=1.15in), talk = beamer, web

series:                          # order here = legend order everywhere
  old = prior "model v1"
  new = ours  "model v2"
  *   = measured

fig decay [wide]:
  xy decay: t -> y, logy         # kind dataset: x -> y
    by: series
    hollow: outlier "outlier"
    key: upper right
  slides: split sample           # per-medium variants
  reveal: none, old, new         # slide build steps
  caption: Signal against time.
```

- kinds: `xy`, `strip`, `parity`, `heatmap`, `table`, and diagrams `chain`, `flow`, `geometry`. `fig kinds` lists them, `fig help <kind>` shows fields.
- `key[slides]: ...` applies only on slides. `ylim: a = 0..1; b = 0..2` sets values per panel.
- no colors or font sizes in specs. if you really need one, `color!:` works but gets flagged on every build.

## studio

`fig dev` opens it.

- left: figures. `new` makes one from a dataset.
- middle: the figure's spec. cmd-s saves and rebuilds just that figure. cmd-click a name to jump to it, cmd-[ to go back.
- below: its data. sort, filter (`series == "new" & t < 5`), edit column labels/units, quick plots.
- right: the render at true size. paper / slides / web / web dark, reveal steps, `fit`.
- files: edit `project.figs`, `style.py`, data scripts; `run` a script and dependent figures rebuild.

blockers (bad spec, unknown column, failed build) pop up as *figglesticks*. warnings (overlaps, cramped panels, inconsistencies) show in the list and never block.

## palettes

four built in: `okabe` (default), `rubric`, `sloe`, and `gall`. pick one in the spec header:

```
palette: sloe
```

or `palette = "sloe"` in `figgleton.toml`. see them all side by side in [examples](examples.md#palettes).

## project look

only when a project needs its own colors or drawings:

```python
import figgleton as fig
style = fig.stylesheet("myproject", base="2026.2", extends=["statmech"])
style.tokens(highlight=("#33307A", "#E9E8F4"))
style.fonts(engine="tex")            # real latex
@style.glyph("my_shape")
def my_shape(g, **params): ...
```

packs (`nuclear`, `statmech`, `learning`) hold pieces shared across projects.

## outputs

- paper: `out/paper/<name>.pdf`, already the exact text width, so `\includegraphics{figs/out/paper/name}` with no width.
- slides: `out/slides/<name>_<k>.pdf` per reveal step.
- web: `out/web/<name>.svg` and `<name>_dark.svg`.

## commands

```
fig dev            studio
fig build          [--media paper,slides,web] [--only id] [--force]
fig check          spec errors without rendering
fig lint           consistency across figures (--fix for safe fixes)
fig why <id>       which spec lines + data made a figure
fig style          active stylesheet chain
```

the house style is pinned per project (`style:`), so old figures never shift. `fig upgrade` moves a project to a newer one when you want.
