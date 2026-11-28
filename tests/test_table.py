import pandas as pd
import pytest
from matplotlib.text import Text

import figgleton as fig
from figgleton.build.output import write_extras
from figgleton.kinds import load_all
from figgleton.kinds.table import latex, mpl, tex
from figgleton.render import close, render
from figgleton.spec.parser import parse
from figgleton.spec.resolve import resolve
from figgleton.style.theme import theme

SPEC = """style: 2026.1

fig tab:
  table tab: quantity, value, pct
    groups: group
    sort: order
"""


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("table")
    frame = pd.DataFrame({"order": [2, 0, 1], "group": ["B", "A", "A"], "quantity": ["$D_3$", "$D_2$", "rate_x"],
                          "value": ["0.10", "0.20", "0.30"], "pct": ["5%", "1\u20132", "&"]})
    fig.save("tab", frame, root=root, quantity=fig.text(), value=fig.text(), pct=fig.text(),
             attrs={"keys": ["quantity", "value", "pct"], "columns": ["Quantity", "Value", "Share (%)"],
                    "align": "lrr", "footer": ["All entries in percent; a long footer line " * 3]})
    return root


def rendered(project):
    load_all()
    spec, _ = parse(SPEC, "t.figs")
    plans, diags = resolve(spec, spec.figures[0], "paper", project)
    assert not [d for d in diags if d.level == "error"], diags
    return plans[0], render(plans[0], theme("2026.1", None, "paper", False, spec.series))


def test_escapes():
    assert tex("5% a_b & 1\u20132 $x_1$") == r"5\% a\_b \& 1--2 $x_1$"
    assert mpl("1--2 $a--b$") == "1\u20132 $a--b$"


def test_latex_booktabs():
    out = latex(["A", "B"], ["grp", ["1", "2"], "next", ["3", "4"]], "lr", ["note 5%"])
    assert out.startswith(r"\begin{tabular}{lr}")
    assert r"\multicolumn{2}{l}{\textit{grp}} \\" in out
    assert out.count(r"\addlinespace") == 1
    assert r"\toprule" in out and r"\midrule" in out and r"\bottomrule" in out
    assert r"note 5\%\par" in out


def test_table_render_and_tex(project, tmp_path):
    plan, r = rendered(project)
    try:
        assert len(plan.panels) == 1
        assert not [d for d in r.diagnostics if d.level == "error"], r.diagnostics
        ax = r.context.panels[0].ax
        words = [t.get_text() for t in ax.findobj(Text)]
        assert "Quantity" in words and "Share (%)" in words
        assert words.index("A") < words.index("B")
        assert "rate_x" in words
        assert 1.0 < r.figure.get_size_inches()[0] < 6.0
        files = write_extras(r, tmp_path / "tab")
        assert [p.name for p in files] == ["tab.tex"]
        body = files[0].read_text()
        assert r"rate\_x & 0.30 & \& \\" in body
        assert r"$D_2$ & 0.20 & 1--2 \\" in body
        assert body.index(r"\textit{A}") < body.index(r"\textit{B}")
    finally:
        close(r)
