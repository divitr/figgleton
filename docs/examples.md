# examples

each folder under [examples/](examples/) is a whole project with fake data. to run one:

```sh
cd docs/examples/basics
uv run python figs/make_data.py
uv run fig build . --media paper,slides,web
```

1. [basics](#basics): curves over points, one panel per sample, slide steps
2. [palettes](#palettes): the four built-in palettes, light and dark
3. [media](#media): one spec for paper, slides, web, and poster
4. [ratio](#ratio): model / observed over cases, with groups and flags
5. [facets](#facets): rows x cols grids, header bands, and a "new" split
6. [sweep](#sweep): a ramp family next to observed vs predicted
7. [learning](#learning): curves with seed bands vs whiskers, log axes
8. [annotations](#annotations): end labels, curve labels, spans, and notes
9. [distributions](#distributions): stacked histogram and a heatmap
10. [table](#table): one spec, a pdf and a .tex table
11. [diagrams](#diagrams): a state chain and a geometry drawing
12. [flow](#flow): staged diagram, built up on slides
13. [custom](#custom): a panel drawn in python with the house helpers
14. [stylesheet](#stylesheet): project colors, roles, glyphs, and latex

## basics

model curves over measured points, one panel per sample. legend order comes from `series:`, and the slides build up one model at a time.

![basics](examples/basics/img/basics.png)

```
series:
  v1 = prior "model v1"
  v2 = ours "model v2"
  measured = measured "measured"

fig basics [wide]:
  xy curves: t -> signal
    data: curves, measured
    cols: sample = a, b
    draw: curves = line; measured = errorbar
  reveal: none, v1, v2
```

slide 2 of 3:

![basics slide 2](examples/basics/img/basics_slide_2.png)

[examples/basics](examples/basics/)

## palettes

one figure in each built-in palette, light on top, dark below. the strips show this work, prior, reference, categorical, and ramp.

![palettes](examples/palettes/img/palettes.png)

pick one in any of three places:

```
palette: gall                    # project.figs header
style.palette("gall")            # figs/style.py
palette = "gall"                 # figs/figgleton.toml
```

- okabe (default): okabe-ito blue for this work, orange for the prior, neutral grays.
- rubric: brick red for this work over slate blue-gray, earthy accents, warm grays.
- sloe: damson violet over moss and sage, cool accents, cool grays.
- gall: indigo ink for this work, the sepia it fades to for the prior.

the image comes from building the project once per palette. [examples/palettes](examples/palettes/)

## media

one spec, every medium: paper at the exact text width, slides on a fixed 16:9 canvas with one step per model, web in light and dark, and a poster. nothing in the spec is per-medium.

![media](examples/media/img/media.png)

```
venues: paper = article(margin=1.15in), talk = beamer, web, poster

fig trend [wide]:
  xy curves: t -> signal
    spread: band
  xy ratio: t -> ratio
    draw: linepoint
    reference: y = 1
  reveal: none, v1, v2
```

```sh
uv run fig build . --media paper,slides,web,poster
```

[examples/media](examples/media/)

## ratio

model / observed over categories, with groups, a "new in v2" rule, observed bars at 1, an off-scale point with its value, and a hollow flagged point.

![ratio](examples/ratio/img/ratio.png)

```
strip ratio: case -> ratio
  groups: group
  new: new "new in v2" in v2
  refbar: ref_rel "observed $\pm1\sigma$"
  offscale: "{ratio:.2f}"
  hollow: flagged "flagged, not counted"
  reference: y = 1
```

[examples/ratio](examples/ratio/)

## facets

a 2 x 3 grid from two key columns, on shared axes, with header bands over the columns, letters, and one legend on top. `slides: split probe` gives one slide per row.

![grid](examples/facets/img/grid.png)

```
xy grid: x -> y
  cols: cond = a, b, c
  rows: probe = slow, fast
  header: cond_label
  ylabel: slow = "slow response $y$"; fast = "fast response $y$"
share: both
slides: split probe
```

stacked strips share the group bands and the "new in v2" split; each row gets its own limits and ticks.

![bench](examples/facets/img/bench.png)

```
strip bench: case -> ratio
  rows: metric = mean, width
  groups: group
  new: new "new in v2" in v2
  ylim: mean = 0.94..1.06; width = 0.85..1.15
slides: split metric
```

the slow row on a slide:

![grid slide](examples/facets/img/grid_slide.png)

[examples/facets](examples/facets/)

## sweep

a family of curves over a parameter (`"$k=*$" = ramp` gives the ordered colors), next to observed vs predicted on log axes. hollow points set each line's scale and are held out.

![sweep](examples/sweep/img/sweep.png)

```
sweep sweep: x -> y
  data: sweep, sweep_theory
  draw: sweep_theory = line; sweep = points
  spread: whisker
  hollow: held_out "held out"
  loglog
parity sweep: predicted -> y
  reference: identity "prediction"
  limits: square pad 1.6x
```

[examples/sweep](examples/sweep/)

## learning

loss against training set size per task, median over seeds. the script computes the min-max spread with `fig.transforms.median_range`; lines draw it as a band, points as whiskers. log axes with $10^k$ ticks.

![learning](examples/learning/img/learning.png)

```
learning learning: N -> loss
  cols: task = easy, hard
  draw: "model a" = line; "model b" = line; baseline = points; rate = line
  header: task_label
  loglog
  xfmt: sci
  yfmt: sci
```

[examples/learning](examples/learning/)

## annotations

text that sits on the data: labels at curve ends, a shaded span, a labeled reference line, labels along curves instead of a legend, and a note that shows up with v2 on slides.

![annotations](examples/annotations/img/annotations.png)

```
xy family: t -> y
  label: end end_label
  span: x 0..1.5 "warm-up"
  reference: x = 8 "cutoff"
xy fit: t -> y
  label: at v1 8.5 "model v1" 0.1; v2 8.5 "model v2" -0.1
  note: upper right "$\chi^2/\nu$ = 1.1" in v2
legend: none
```

[examples/annotations](examples/annotations/)

## distributions

a histogram stacked by component, and a heatmap where the cell text comes from the data.

![stack](examples/distributions/img/stack.png) ![grid](examples/distributions/img/grid.png)

```
stacked components: x -> count
  by: component
  step

heatmap grid: width, depth -> gain
  text: cell_text
  text-color: dark = white
  cmap: diverging
```

[examples/distributions](examples/distributions/)

## table

a booktabs table with italic group rows and a wrapped footer. the same spec writes `out/paper/summary.pdf` and `out/paper/summary.tex`, for `\input`. column titles, alignment, and the footer live in the dataset's attrs.

![table](examples/table/img/summary.png)

```
fig summary:
  table summary: case, scale, bias_v1, bias_v2, width_v1, width_v2, cover
    groups: group
    sort: order
  media: paper
```

```tex
\begin{tabular}{lrrrrrr}
\toprule
case & scale $s$ & bias, v1 & bias, v2 & width, v1 & width, v2 & within $2\sigma$ \\
\midrule
\multicolumn{7}{l}{\textit{low noise}} \\
case 1 & 1.0 & $+0.018$ & $-0.003$ & 0.048 & 0.048 & 96\% \\
...
```

[examples/table](examples/table/)

## diagrams

a chain of states with branches, and a geometry drawing: curves from expressions, a filled region, and a path of arrows.

![chain](examples/diagrams/img/chain.png) ![landscape](examples/diagrams/img/landscape.png)

```
chain:
  node a = A "ready" at 0,0 above "start"
  node c = C "done" at 1,1
  a -> c "30%" emit g "signal path"

geometry:
  curve u = 0.25*x**4 - 0.6*x**2 + 0.5 over -2.1..2.1 ink lw 1.2
  fill above top
  path jump from -1.1, 0.2 dot:
    arrow to 0, 0.75 "jump" at -0.75, 0.72
    arrow to 1.05, 0.24 "settle" at 0.78, 0.72
```

[examples/diagrams](examples/diagrams/)

## flow

a staged diagram: each stage is a python function in figs/style.py with its own color, and the flow kind lays them out with arrows between. on slides it builds up one stage at a time, and `icons` writes each stage as its own small file.

![pipeline](examples/flow/img/pipeline.png)

```
flow: sample, drift, merge, count
  data: flow_cloud, flow_counts
  reveal: cumulative
  icons: each notext transparent
```

```python
style.tokens(sample=("#2E4A7A", "#E6ECF5"), ...)

@style.stage("sample")
def sample(g):
    c = g.frame("cloud")
    for p in g.o + c[["x", "y"]].to_numpy():
        g.blob(p, 0.045)
```

slide 2 of 4:

![pipeline slide 2](examples/flow/img/pipeline_slide_2.png)

[examples/flow](examples/flow/)

## custom

when no kind fits, a panel can be a python function. it still gets the house marks, legend, and reveal layers, plus the helpers figgleton uses itself: a zoom inset, a gap arrow, and a callout.

![trace](examples/custom/img/trace.png)

```
custom: panel.py
  data: trace
```

```python
def draw(ctx):
    mark, layer = ctx.series("v2", "line")
    marks.line(ctx.ax, x, y, mark, (ctx, layer))
    annotate.zoom(ctx, (4.75, 5.25), (0.74, 0.96), layer="v2")
    annotate.gap(ctx, 9.5, y1, y2, "drift")
    annotate.callout(ctx, (3.05, 1.12), "broad bump")
```

[examples/custom](examples/custom/)

## stylesheet

a project color, a role that uses it, a glyph drawn in python and placed in a plot, and real latex text.

![glow](examples/stylesheet/img/glow.png)

```python
style = fig.stylesheet("example", base="2026.2")
style.tokens(glow=("#33307A", "#E9E8F4"))
style.role("fit", color="glow", ls="-", marker=None)
style.fonts(engine="tex")

@style.glyph("lamp")
def lamp(g, rays=5, **_): ...
```

```
series:
  fit = fit "fit"

  xy glow: x -> y
    glyph: lamp at 0.85, 0.3 width 0.5in
```

[examples/stylesheet](examples/stylesheet/)
