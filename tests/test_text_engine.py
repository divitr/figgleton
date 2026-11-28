from __future__ import annotations

import pytest

import figgleton as fig
from figgleton.style import engine
from figgleton.style.scope import using
from figgleton.style.theme import theme


def test_stylesheet_tex_engine_sets_usetex():
    sheet = fig.stylesheet("t", base="2026.2")
    sheet.fonts(engine="tex", preamble=[r"\usepackage{amsmath}"])
    with using(sheet):
        rc = theme(version="2026.2", venue_spec="neurips", medium="paper").rc()
        assert engine.is_tex()
    assert rc["text.usetex"] is True
    assert rc["text.latex.preamble"] == r"\usepackage{amsmath}"
    plain = theme(version="2026.2", venue_spec="neurips", medium="paper").rc()
    assert plain["text.usetex"] is False


def test_engine_context_and_declared():
    with engine.using("latex"):
        assert engine.current()[0] == "tex"
        assert "amssymb" in engine.rc()["text.latex.preamble"]
    assert not engine.is_tex()
    assert engine.declared(None, {"engine": "tex"}) == "tex"
    with pytest.raises(ValueError):
        engine.normal("troff")


def test_figure_scope_overrides_sizes_and_rc():
    class Plan:
        id = "f"
        options = {"sizes": "label = 12; tick = 11", "rc": "axes.grid = true"}
    th = theme(version="2026.1", venue_spec="article", medium="paper")
    base = th.size("label")
    with engine.figure_scope(Plan()):
        assert th.size("label") == pytest.approx(12.0)
        assert th.rc()["axes.grid"] is True
    assert th.size("label") == pytest.approx(base)
