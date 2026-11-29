from __future__ import annotations

import hashlib
import itertools
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import figgleton as fig
from figgleton.build.project import open_project
from figgleton.spec.parser import parse
from figgleton.style import cvd, dark, palette, tokens
from figgleton.style.palettes import CANDIDATES, DEFAULT, OKABE_2026, PALETTES, get
from figgleton.style.scope import defined
from figgleton.style.theme import theme

ROOT = Path(__file__).resolve().parents[1]
SIM = ("deutan", "protan", "tritan")
ROLES = ("ours", "prior", "reference", "measured", "theory", "excluded", "second")
SEQ = ("categorical", "ranked", "dark_categorical", "dark_ranked", "ramp", "ramp_dark", "sequential",
       "sequential_dark", "diverging", "diverging_dark")
PINNED = {
    ("specimen", "paper", "ce_strip"): "b4e6eb019de5e738",
    ("specimen", "paper", "xs_overlay"): "389a7fa1a646bad6",
    ("specimen", "paper", "gap_heatmap"): "5a13f1e001f57acf",
    ("specimen", "slides", "xs_overlay"): "baed4272a6f4a84e",
    ("freya", "paper", "bench_angular"): "70d0d97f8097091e",
    ("saddle", "paper", "figure2"): "5b6eea3d53c00b3d",
    ("rbdsm", "paper", "fig2"): "b81e2b16d7a2b6b0",
}


def pixels(path: Path) -> str:
    return hashlib.sha256(np.asarray(Image.open(path).convert("RGBA")).tobytes()).hexdigest()[:16]


def stage(tmp: Path, name: str, toml: str = "", spec_line: str = "", style_line: str = "") -> Path:
    src = ROOT / "parity" / name / "figs"
    figs = tmp / name / "figs"
    shutil.copytree(src, figs, ignore=shutil.ignore_patterns("out", "data", "__pycache__"))
    (figs / "data").symlink_to(src / "data")
    if toml:
        cfg = figs / "figgleton.toml"
        cfg.write_text(toml + "\n" + (cfg.read_text() if cfg.exists() else ""))
    if spec_line:
        spec = figs / "project.figs"
        spec.write_text(spec_line + "\n" + spec.read_text())
    if style_line:
        style = figs / "style.py"
        style.write_text(style.read_text() + "\n" + style_line + "\n")
    return figs


def build(figs: Path, medium: str, ids) -> Path:
    cmd = [sys.executable, "-m", "figgleton.cli", "build", str(figs), "--media", medium, "--only", ",".join(ids),
           "--jobs", "2", "--force"]
    subprocess.run(cmd, check=True, capture_output=True, cwd=ROOT)
    return figs / "out" / medium


def mini(tmp: Path, spec_line: str = "", toml: str = "", style: str | None = None) -> Path:
    figs = tmp / "figs"
    figs.mkdir(parents=True)
    (figs / "project.figs").write_text("style: 2026.2\n" + (spec_line + "\n" if spec_line else ""))
    if toml:
        (figs / "figgleton.toml").write_text(toml + "\n")
    if style is not None:
        (figs / "style.py").write_text("import figgleton as fig\n\nstyle = fig.stylesheet('mini', base='2026.2')\n"
                                       + style + "\n")
    return figs


def colors_in(project) -> dict:
    with project.using():
        light = theme("2026.2", medium="paper")
        night = theme("2026.2", medium="paper", dark=True)
        return {"ours": light.color("ours"), "prior": light.color("prior"), "cat": tuple(tokens.CATEGORICAL),
                "ramp": palette.ramp(4), "dark": night.color("ours"), "dark_cat": tuple(dark.CATEGORICAL)}


def test_cvd_metric_sane():
    assert cvd.de2000("#ffffff", "#ffffff") == 0.0
    assert cvd.de2000("#000000", "#ffffff") == pytest.approx(100.0, abs=0.5)
    assert cvd.simulate("#808080", "deutan").upper() in ("#808080", "#7F7F7F", "#818181")


def test_registry_names_and_default():
    assert list(PALETTES) == ["okabe", "rubric", "sloe", "gall"]
    assert DEFAULT == "okabe" and PALETTES["okabe"] is OKABE_2026
    assert all(PALETTES[n]["name"] == n for n in PALETTES)
    with pytest.raises(ValueError, match="did you mean 'sloe'"):
        get("sloo")


def test_house_default_unchanged():
    assert tokens.COLORS["ours"] == "#0072B2"
    assert tokens.CATEGORICAL[0] == "#0072B2"
    assert dark.color("ours") == "#56A8E0"
    assert palette.ramp(3) == palette.ramp_of(OKABE_2026["seq"]["ramp"], 3)
    base = {k: tokens.COLORS[k] for k in OKABE_2026["colors"]}
    assert base == OKABE_2026["colors"]


@pytest.mark.parametrize("name", list(PALETTES))
def test_palette_complete_with_dark_variants(name):
    spec = PALETTES[name]
    for key in ROLES:
        assert key in spec["colors"] and key in spec["dark"]
    for key in SEQ:
        assert key in spec["seq"], key
    assert len(spec["seq"]["categorical"]) == len(spec["seq"]["dark_categorical"]) == 8
    assert spec["dark"]["ours"] != spec["colors"]["ours"]
    assert palette.lightness(spec["dark"]["ours"]) > palette.lightness(spec["colors"]["ours"])


@pytest.mark.parametrize("name", sorted(CANDIDATES))
def test_palette_colorblind_and_grayscale_safe(name):
    spec = PALETTES[name]
    seq = spec["seq"]
    for night in (False, True):
        cats = seq["dark_categorical" if night else "categorical"]
        assert cvd.distance(cats[0], cats[1]) > 25
        for k in SIM:
            assert cvd.distance(cats[0], cats[1], k) > 20
            assert cvd.worst(cats, k)[0] > (6.5 if night else 8.0)
        assert cvd.worst(cats)[0] > 11
        assert cvd.gray_gap(cats[0], cats[1]) > (12 if night else 20)
        for n in range(2, 9):
            ls = [palette.lightness(c) for c in palette.ramp_of(seq["ramp_dark" if night else "ramp"], n)]
            assert all(b < a for a, b in zip(ls, ls[1:]))
    assert palette.lightness(spec["colors"]["measured"]) < 15
    assert palette.lightness(spec["dark"]["measured"]) > 85


def test_rubric_and_sloe_are_distinct():
    sep = cvd.separation(PALETTES["rubric"], PALETTES["sloe"])
    for tag in ("light", "dark"):
        assert sep[tag + " ours"] > 25
        assert sep[tag + " prior"] > 25
        assert sep[tag + " categorical"] > 12
        assert sep[tag + " ramp"] > 20
    rubric, sloe = palette.lch(PALETTES["rubric"]["colors"]["ours"]), palette.lch(PALETTES["sloe"]["colors"]["ours"])
    assert 20 <= rubric[2] <= 50 and 295 <= sloe[2] <= 325
    assert palette.lch(PALETTES["rubric"]["colors"]["prior"])[2] > 200
    assert 100 <= palette.lch(PALETTES["sloe"]["colors"]["prior"])[2] <= 150


@pytest.mark.parametrize("a,b", list(itertools.combinations(PALETTES, 2)))
def test_every_pair_of_palettes_differs(a, b):
    sep = cvd.separation(PALETTES[a], PALETTES[b])
    for tag in ("light", "dark"):
        assert max(sep[tag + " ours"], sep[tag + " prior"]) > 15
        assert sep[tag + " ours"] > 10
        assert sep[tag + " categorical"] > 9


@pytest.mark.parametrize("name", list(PALETTES))
def test_selectable_from_spec(tmp_path, name):
    project = open_project(mini(tmp_path, spec_line=f"palette: {name}"))
    assert project.palette_choice == (name, "spec")
    got = colors_in(project)
    assert got["ours"] == PALETTES[name]["colors"]["ours"]
    assert got["cat"] == PALETTES[name]["seq"]["categorical"]
    assert got["ramp"] == palette.ramp_of(PALETTES[name]["seq"]["ramp"], 4)
    assert got["dark"] == PALETTES[name]["dark"]["ours"]
    assert got["dark_cat"] == PALETTES[name]["seq"]["dark_categorical"]


@pytest.mark.parametrize("name", list(PALETTES))
def test_selectable_from_toml(tmp_path, name):
    project = open_project(mini(tmp_path, toml=f'palette = "{name}"'))
    assert project.palette_choice == (name, "figgleton.toml")
    assert colors_in(project)["prior"] == PALETTES[name]["colors"]["prior"]


@pytest.mark.parametrize("name", list(PALETTES))
def test_selectable_from_stylesheet(tmp_path, name):
    project = open_project(mini(tmp_path, style=f'style.palette("{name}")'))
    assert project.palette_choice == (name, "stylesheet")
    got = colors_in(project)
    assert got["ours"] == PALETTES[name]["colors"]["ours"]
    assert got["dark"] == PALETTES[name]["dark"]["ours"]
    assert project.stylesheet.describe()["palette"] == name


def test_precedence_stylesheet_over_spec_over_toml(tmp_path):
    both = open_project(mini(tmp_path / "a", spec_line="palette: sloe", toml='palette = "gall"'))
    assert both.palette_choice == ("sloe", "spec")
    assert colors_in(both)["ours"] == PALETTES["sloe"]["colors"]["ours"]
    every = open_project(mini(tmp_path / "b", spec_line="palette: sloe", toml='palette = "gall"',
                              style='style.palette("rubric")'))
    assert every.palette_choice == ("rubric", "stylesheet")
    assert colors_in(every)["ours"] == PALETTES["rubric"]["colors"]["ours"]
    none = open_project(mini(tmp_path / "c"))
    assert none.palette_choice == ("okabe", "default")
    assert colors_in(none)["ours"] == "#0072B2"


def test_own_role_colors_beat_palette(tmp_path):
    project = open_project(mini(tmp_path, spec_line="palette: gall", style='style.tokens(ours="#123456")'))
    got = colors_in(project)
    assert got["ours"] == "#123456"
    assert got["prior"] == PALETTES["gall"]["colors"]["prior"]
    sheet = fig.stylesheet("probe").palette("rubric", colors={"prior": "#654321"})
    with sheet.use():
        assert theme("2026.2").color("ours") == PALETTES["rubric"]["colors"]["ours"]
        assert theme("2026.2").color("prior") == "#654321"
        assert not defined("colors", "ours")


def test_unknown_palette_errors(tmp_path):
    _, diags = parse("style: 2026.2\npalette: rubrc\n")
    assert [d.level for d in diags] == ["error"]
    assert "unknown palette 'rubrc'" in diags[0].message and "did you mean 'rubric'" in diags[0].hint
    project = open_project(mini(tmp_path / "t", toml='palette = "gal"'))
    errs = [d for d in project.diagnostics if d.level == "error"]
    assert errs and "did you mean 'gall'" in errs[0].hint
    project = open_project(mini(tmp_path / "s", style='style.palette("slow")'))
    errs = [d for d in project.diagnostics if d.level == "error"]
    assert errs and "did you mean 'sloe'" in errs[0].message


def test_palette_in_job_hash_and_provenance(tmp_path):
    from figgleton.build.engine import plan_jobs
    base = mini(tmp_path / "a")
    (base / "project.figs").write_text("style: 2026.2\nfig one:\n  xy d: x -> y\n")
    other = mini(tmp_path / "b", toml='palette = "gall"')
    (other / "project.figs").write_text("style: 2026.2\nfig one:\n  xy d: x -> y\n")
    h1 = plan_jobs(open_project(base), ("paper",))[0].hash
    h2 = plan_jobs(open_project(other), ("paper",))[0].hash
    assert h1 != h2


def test_fig_style_prints_palette(tmp_path):
    figs = mini(tmp_path, spec_line="palette: sloe")
    out = subprocess.run([sys.executable, "-m", "figgleton.cli", "style", str(figs)], capture_output=True, text=True,
                         cwd=ROOT).stdout
    assert "palette sloe (from spec" in out


def test_lsp_completes_palette_names():
    from figgleton.lsp.analysis import Analyzer
    got = [i["label"] for i in Analyzer().complete("style: 2026.2\npalette: \n", None, 1, 9)]
    assert got[:4] == ["okabe", "rubric", "sloe", "gall"]


@pytest.fixture(scope="module")
def builds(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("palette_builds")
    out = {}
    spec = stage(tmp / "default", "specimen")
    out["specimen", "paper"] = build(spec, "paper", ("ce_strip", "xs_overlay", "gap_heatmap"))
    out["specimen", "slides"] = build(spec, "slides", ("xs_overlay",))
    pinned = stage(tmp / "pinned", "specimen", toml='palette = "okabe"')
    out["pinned", "paper"] = build(pinned, "paper", ("ce_strip",))
    for name, fid, how in (("freya", "bench_angular", "toml"), ("saddle", "figure2", "spec"),
                           ("rbdsm", "fig2", "toml")):
        kw = {"toml": 'palette = "gall"'} if how == "toml" else {"spec_line": "palette: sloe"}
        out[name, "paper"] = build(stage(tmp / "chosen", name, **kw), "paper", (fid,))
    gall = stage(tmp / "gall", "specimen", spec_line="palette: gall")
    out["gall", "paper"] = build(gall, "paper", ("ce_strip",))
    return out


@pytest.mark.parametrize("key", sorted(PINNED))
def test_renders_unchanged(builds, key):
    project, medium, fid = key
    assert pixels(builds[project, medium] / f"{fid}.png") == PINNED[key]


def test_explicit_okabe_is_identical_and_gall_differs(builds):
    default = pixels(builds["specimen", "paper"] / "ce_strip.png")
    assert pixels(builds["pinned", "paper"] / "ce_strip.png") == default
    assert pixels(builds["gall", "paper"] / "ce_strip.png") != default
