import json

import numpy as np
import pandas as pd
import pytest

import figgleton as fig
from figgleton.data import transforms as T
from figgleton.data.expr import ExprError, evaluate, evaluate_rows, minus, pct, sig, template, template_rows
from figgleton.data.readers import load_file, melt, read_frame, records
from figgleton.data.store import Dataset, catalog, digest_file, load, sidecar

MINUS = "\u2212"


def nubar_frame():
    rows = []
    for s, k in (("v3.0", 0.135), ("v2.0.2", 0.15)):
        for x in range(5):
            rows.append({"series": s, "En": float(x), "nubar": 2.4 + k * x, "err": 0.01})
    return pd.DataFrame(rows)


def save_nubar(root):
    return fig.save("nubar", nubar_frame(), root=root, series=fig.series(),
                    En=("$E_n$", "incident energy", "MeV"), nubar=("$\\bar\\nu$", "mean multiplicity"),
                    err=fig.err("nubar"))


def test_save_load_roundtrip(tmp_path):
    p = save_nubar(tmp_path)
    assert p.name == "nubar.parquet" and sidecar(p).name == "nubar.meta.json"
    ds = load("nubar", tmp_path)
    assert ds.columns == ["series", "En", "nubar", "err"]
    assert ds.quantity("En").axis_label() == "incident energy $E_n$ (MeV)"
    assert ds.role("series") == "series"
    lo, hi = ds.err("nubar")
    assert np.allclose(lo, 0.01) and np.allclose(hi, 0.01)
    assert pd.api.types.is_string_dtype(ds.frame["series"].dtype)


def test_save_is_deterministic(tmp_path):
    save_nubar(tmp_path / "a")
    save_nubar(tmp_path / "b")
    a, b = tmp_path / "a" / "nubar.parquet", tmp_path / "b" / "nubar.parquet"
    assert a.read_bytes() == b.read_bytes()
    assert digest_file(a) == digest_file(b)
    fig.save("nubar", nubar_frame(), root=tmp_path / "b", series=fig.series())
    assert digest_file(a) != digest_file(b)


def test_save_inputs(tmp_path):
    fig.save("d", {"x": np.arange(3), "tag": "k", "y": [1.0, np.nan, 3.0]}, root=tmp_path)
    ds = load("d", tmp_path)
    assert list(ds.frame["tag"]) == ["k"] * 3 and np.isnan(ds.col("y")[1])
    fig.save("r", [{"a": 1, "b": "x"}, {"a": 2, "c": None}], root=tmp_path)
    ds = load("r", tmp_path)
    assert ds.columns == ["a", "b", "c"]
    assert ds.frame["b"].isna().tolist() == [False, True]
    arr = np.zeros(3, dtype=[("t", "f8"), ("name", "U4")])
    arr["name"] = ["p", "q", "r"]
    fig.save("s", arr, root=tmp_path)
    ds = load("s", tmp_path)
    assert list(ds.frame["name"]) == ["p", "q", "r"] and ds.role("name") == "key"
    fig.save("m", pd.DataFrame({"v": [1, "a", None]}), root=tmp_path)
    ds = load("m", tmp_path)
    assert list(ds.frame["v"][:2]) == ["1", "a"] and pd.isna(ds.frame["v"][2])


def test_save_errors(tmp_path):
    with pytest.raises(KeyError, match="no column"):
        fig.save("x", {"a": [1]}, root=tmp_path, b=fig.key())
    with pytest.raises(KeyError, match="missing column"):
        fig.save("x", {"a": [1.0]}, root=tmp_path, a=fig.err("zz"))
    with pytest.raises(ValueError, match="different lengths"):
        fig.save("x", {"a": [1, 2], "b": [1]}, root=tmp_path)


def test_attrs_jsonable(tmp_path):
    fig.save("a", {"x": [1.0]}, root=tmp_path, attrs={"n": np.int64(3), "v": np.array([1.5, np.inf]),
                                                    "p": tmp_path, "s": {2, 1}})
    side = json.loads((tmp_path / "a.meta.json").read_text())
    assert side["attrs"] == {"n": 3, "v": [1.5, None], "p": str(tmp_path), "s": [1, 2]}


def test_catalog(tmp_path):
    save_nubar(tmp_path)
    cat = catalog(tmp_path)
    cols = cat["nubar"]["columns"]
    assert cols["series"]["levels"] == ["v3.0", "v2.0.2"]
    assert cols["En"]["min"] == 0 and cols["En"]["max"] == 4
    assert cols["En"]["quantity"]["unit"] == "MeV"
    assert cols["err"]["role"] == "err"
    assert cat["nubar"]["digest"]


def test_load_without_sidecar(tmp_path):
    pd.DataFrame({"series": ["a", "b"], "target": ["U", "Pu"], "x": [1, 2], "ok": [True, False]}).to_csv(
        tmp_path / "t.csv", index=False)
    ds = load("t", tmp_path)
    assert ds.role("series") == "series" and ds.role("target") == "key" and ds.role("x") == "value"
    assert ds.role("ok") == "flag"


def test_melt_and_npz(tmp_path):
    tau = np.arange(24, dtype=float).reshape(2, 3, 4)
    frame = melt({"tau": tau}, {"tau": ("dataset", "eps", "replicate")}, {"eps": [0.1, 0.2, 0.3],
                                                                           "dataset": ["a", "b"]})
    assert len(frame) == 24 and list(frame.columns) == ["dataset", "eps", "replicate", "tau"]
    row = frame[(frame.dataset == "b") & (frame.eps == 0.2) & (frame.replicate == 3)]
    assert row.tau.item() == tau[1, 1, 3]
    with pytest.raises(ValueError, match="length"):
        melt({"tau": tau}, {"tau": ("d", "eps", "r")}, {"eps": [1, 2]})
    np.savez(tmp_path / "b.npz", eps=np.array([0.1, 0.2, 0.3]), tau=tau, version=np.array(2))
    ds = load_file(tmp_path / "b.npz", axes={"tau": ("dataset", "eps", "replicate")})
    assert len(ds) == 24 and ds.attrs["version"] == 2
    assert sorted(ds.frame.eps.unique()) == [0.1, 0.2, 0.3]
    auto = read_frame(tmp_path / "b.npz")
    assert "eps" in auto.columns and len(auto) == 24


def test_melt_merges_shared_axes():
    out = melt({"a": np.ones((2, 3)), "b": np.zeros(2)}, {"a": ("i", "j"), "b": ("i",)})
    assert len(out) == 6 and set(out.columns) == {"i", "j", "a", "b"}


def test_h5(tmp_path):
    h5py = pytest.importorskip("h5py")
    with h5py.File(tmp_path / "x.h5", "w") as h:
        h["x"] = np.arange(4.0)
        h["y"] = np.arange(4.0) ** 2
        h.attrs["label"] = "run"
    ds = load("x", tmp_path)
    assert list(ds.col("y")) == [0, 1, 4, 9] and ds.attrs["label"] == "run"


def test_records():
    obj = {"distributions": [{"system": "U235", "v3.0": {"P": [0.1, 0.9], "nubar": 2.4},
                              "v2": {"P": [0.2, 0.8], "nubar": 2.41}}]}
    frame = records(obj, "distributions.*.{series}")
    assert len(frame) == 4
    assert set(frame.columns) == {"system", "series", "nubar", "i", "P"}
    assert frame[frame.series == "v2"].P.tolist() == [0.2, 0.8]
    flat = records(obj, "distributions.*.{series}", explode=False)
    assert len(flat) == 2
    with pytest.raises(KeyError, match="no key"):
        records(obj, "distribution")


def test_json_file(tmp_path):
    (tmp_path / "j.json").write_text(json.dumps({"rows": [{"a": 1}, {"a": 2}], "note": "x"}))
    ds = load("j", tmp_path)
    assert ds.col("a").tolist() == [1, 2] and ds.attrs["note"] == "x"


def test_text_table(tmp_path):
    (tmp_path / "f.txt").write_text("1 2 3.5\n4 5 6.5\n")
    ds = load_file(tmp_path / "f.txt", columns=["A", "Z", "tke"])
    assert ds.col("tke").tolist() == [3.5, 6.5]


def replicate_frame():
    rng = np.random.default_rng(1)
    rows = []
    for s in ("ours", "prior"):
        for r in range(5):
            for x in (1.0, 2.0, 3.0):
                rows.append({"series": s, "replicate": r, "x": x, "y": x + rng.normal(0, 0.1)})
    return Dataset("rep", pd.DataFrame(rows), {"series": fig.series()})


def test_median_range():
    ds = replicate_frame()
    out = T.median_range(ds, over="replicate")
    assert len(out) == 6 and {"y", "y_err_lo", "y_err_hi", "n"} <= set(out.columns)
    assert "replicate" not in out.columns and "x" in out.columns
    lo, hi = out.err("y")
    sub = ds.frame[(ds.frame.series == "ours") & (ds.frame.x == 1.0)].y
    assert out.frame.y[0] == pytest.approx(sub.median())
    assert lo[0] == pytest.approx(sub.median() - sub.min()) and hi[0] == pytest.approx(sub.max() - sub.median())
    assert out.column_meta("y").extra["spread"] == "median_range"


def test_mean_se():
    out = T.mean_se(replicate_frame(), over="replicate")
    sub = replicate_frame().frame.query("series == 'prior' and x == 2.0").y
    row = out.frame.query("series == 'prior' and x == 2.0")
    assert row.y.item() == pytest.approx(sub.mean())
    assert row.y_se.item() == pytest.approx(sub.std(ddof=1) / np.sqrt(5))
    assert out.err_columns("y") == ("y_se", "y_se")


def test_ratio_series_and_columns(tmp_path):
    save_nubar(tmp_path)
    ds = load("nubar", tmp_path)
    r = T.ratio(ds, "v3.0", "v2.0.2")
    assert list(r.frame.series.unique()) == ["v3.0"]
    assert r.frame.nubar[1] == pytest.approx((2.4 + 0.135) / (2.4 + 0.15))
    lo, _ = r.err("nubar")
    a, b = 2.4 + 0.135, 2.4 + 0.15
    assert lo[1] == pytest.approx(a / b * np.hypot(0.01 / a, 0.01 / b))
    assert "err" not in r.columns
    star = T.ratio(ds, "*", "v2.0.2")
    assert list(star.frame.series.unique()) == ["v3.0"]
    c = T.ratio(ds, "nubar", "En")
    assert "nubar_over_En" in c.columns
    with pytest.raises(T.TransformError, match="did you mean"):
        T.ratio(ds, "v3.0", "v2.0.3")


def test_ratio_interpolates():
    f = pd.DataFrame({"series": ["a"] * 3 + ["b"] * 2, "x": [0.5, 1.0, 1.5, 0.0, 2.0],
                      "y": [1.0, 1.0, 1.0, 2.0, 4.0]})
    r = T.ratio(Dataset("d", f), "a", "b")
    assert r.frame.y.tolist() == pytest.approx([1 / 2.5, 1 / 3, 1 / 3.5])


def test_normalize():
    f = pd.DataFrame({"series": ["a", "a", "b", "b"], "x": [0, 1, 0, 1], "y": [1.0, 3.0, 2.0, 2.0]})
    out = T.normalize(Dataset("d", f), "y")
    assert out.frame.y.tolist() == [0.25, 0.75, 0.5, 0.5]
    out = T.normalize(Dataset("d", f), "y", to="max")
    assert out.frame.y.tolist() == pytest.approx([1 / 3, 1, 1, 1])


def test_hist_and_rebin():
    x = np.random.default_rng(0).normal(size=3000)
    h = T.hist(x, bins=20, range=(-4, 4), density=True)
    assert len(h) == 20 and h.err_columns("density") == ("density_err", "density_err")
    assert np.sum(h.col("density") * np.diff(np.linspace(-4, 4, 21))) == pytest.approx(1.0)
    p = T.hist(x, bins=[-10, 0, 10], percent=True)
    assert p.col("percent").sum() == pytest.approx(100)
    c = T.hist(x, bins=20, range=(-4, 4))
    rb = T.rebin(c, "value", "count", np.linspace(-4, 4, 5))
    assert len(rb) == 4 and rb.col("count").sum() == c.col("count").sum()
    assert np.allclose(rb.col("count_err"), np.sqrt(rb.col("count")))


def test_quantiles_and_cumulative():
    ds = Dataset("d", pd.DataFrame({"v": np.arange(101.0)}))
    q = T.quantiles(ds, "v", (0.1, 0.5))
    assert q.col("v").tolist() == [10.0, 50.0]
    cdf = T.cumulative(ds, "v", normalize=True)
    assert cdf.col("cdf")[-1] == 1.0
    f = Dataset("d", pd.DataFrame({"x": [2, 1, 3], "y": [1.0, 2.0, 3.0]}))
    cs = T.cumulative(f, "y", x="x")
    assert cs.col("y_cum").tolist() == [2.0, 3.0, 6.0]


def test_kde_reflect_engines_agree():
    z = np.random.default_rng(2).uniform(-1, 1, 400)
    a = T.kde_reflect(z, bounds=(-1, 1), grid=101, engine="numpy")
    b = T.kde_reflect(z, bounds=(-1, 1), grid=101, engine="auto")
    assert np.allclose(a.col("density"), b.col("density"), rtol=1e-6)
    area = np.trapezoid(a.col("density"), a.col("value"))
    assert area == pytest.approx(1.0, abs=0.01)
    assert a.col("density")[0] > 0.35


def test_powerlaw():
    x = np.logspace(0, 2, 20)
    ds = Dataset("d", pd.DataFrame({"x": x, "y": 3.0 * x ** -1.5}))
    out = T.powerlaw(ds, "x", "y")
    assert out.attrs["slope"] == pytest.approx(-1.5) and out.attrs["prefactor"] == pytest.approx(3.0)
    assert np.allclose(out.col("y_fit"), out.col("y"))


def test_aggregate_derive_where():
    ds = replicate_frame()
    agg = T.aggregate(ds, "series", "max", "y")
    assert len(agg) == 2 and agg.columns == ["series", "y"]
    d = T.derive(ds, "z", "2 * y + x")
    assert np.allclose(d.col("z"), 2 * ds.col("y") + ds.col("x"))
    assert len(T.where(ds, "x > 1.5")) == 20
    with pytest.raises(T.TransformError, match="unknown name"):
        T.derive(ds, "z", "2 * yy")


def test_apply_pipeline(tmp_path):
    ds = replicate_frame()
    out = T.apply(ds, "median_range over replicate; ratio ours / prior; derive pc = 100 * (y - 1)")
    assert list(out.frame.series.unique()) == ["ours"] and "pc" in out.columns
    kde = T.apply(Dataset("z", pd.DataFrame({"z": np.linspace(-0.9, 0.9, 50)})),
                  "kde z bounds -1..1 grid 64")
    assert len(kde) == 64 and kde.col("z")[0] == -1.0
    h = T.apply(Dataset("e", pd.DataFrame({"e": np.arange(10.0)})), "hist e bins 5 range 0..10 percent")
    assert h.col("percent").tolist() == [20.0] * 5
    sel = T.apply(ds, "select series = ours; where x >= 2; aggregate y mean by x")
    assert sel.col("x").tolist() == [2.0, 3.0]
    with pytest.raises(T.TransformError, match="did you mean 'ratio'"):
        T.apply(ds, "ratoi a / b")
    with pytest.raises(T.TransformError, match="median_range"):
        T.apply(ds, "median_range over rep")


def test_summarize(tmp_path):
    raw = tmp_path / "frag.txt"
    rng = np.random.default_rng(3)
    np.savetxt(raw, np.column_stack([rng.integers(80, 160, 3000), rng.normal(170, 10, 3000)]))
    p = fig.summarize("tke", raw, "hist tke bins 40 range 120..220 density", root=tmp_path / "d",
                      columns=["A", "tke"], tke=("TKE", "total kinetic energy", "MeV"))
    ds = load("tke", tmp_path / "d")
    assert p.exists() and len(ds) == 40
    assert ds.attrs["summary"]["raw_rows"] == 3000
    assert ds.quantity("tke").unit == "MeV"
    q = fig.summarize("q", rng.normal(size=500), lambda d: T.quantiles(d, "value", (0.5,)), root=tmp_path / "d")
    assert load("q", q.parent).col("value").size == 1


def test_expr_template_basics():
    env = {"x": -1.234, "d": 3, "y": 0.0123, "name": "v3.0"}
    assert template("{x:.2f}", env) == MINUS + "1.23"
    assert template("$S^{d}$ and $\\mathrm{d}$", env) == "$S^3$ and $\\mathrm{d}$"
    assert template("$\\frac{a}{d}$", env) == "$\\frac{a}{d}$"
    assert template("$S^{q}$", env) == "$S^{q}$"
    assert template("{{lit}} {name}", env) == "{lit} v3.0"
    assert template("{y:+pct1} {y:pct}", env) == "+1.2% 1%"
    assert template("{x*2:sig2}", env) == MINUS + "2.5"
    assert template("{missing}", env) == "{missing}"
    with pytest.raises(ExprError, match="unknown name"):
        template("{missing}", env, strict=True)
    assert template("{max(x, 0):g}", env) == "0"


def test_expr_helpers():
    assert minus("-3 and v2-1") == MINUS + "3 and v2" + MINUS + "1"
    assert minus("well-known") == "well-known"
    assert pct(-0.05) == MINUS + "5%"
    assert sig(123456, 3) == "123000" and sig(0.00012345, 2) == "0.00012" and sig(9.99, 2) == "10"
    assert sig(-0.5, 2) == MINUS + "0.50"
    with pytest.raises(ExprError, match="did you mean 'nubar'"):
        evaluate("nubr + 1", {"nubar": 1})
    with pytest.raises(ExprError, match="unsupported syntax"):
        evaluate("[a for a in b]", {})
    with pytest.raises(ExprError, match="private"):
        evaluate("x.__class__", {"x": 1})
    with pytest.raises(ExprError, match="failed"):
        evaluate("int('a')", {})
    f = pd.DataFrame({"a": [1, 2], "b": ["p", "q"]})
    assert evaluate_rows("a * 2", f) == [2, 4]
    assert template_rows("{b}={a}", f) == ["p=1", "q=2"]


def test_save_column_named_data(tmp_path):
    frame = pd.DataFrame({"data": [1.0, 2.0], "name": [3.0, 4.0]})
    path = fig.save("cols", frame, root=tmp_path, data=("$d$", "data", None), name=("$n$", "name", None))
    ds = load("cols", tmp_path)
    assert path.exists() and ds.meta["data"].quantity.symbol == "$d$" and ds.meta["name"].quantity.label == "name"
    fig.save("plain", frame, root=tmp_path)
    assert load("plain", tmp_path).frame.shape == (2, 2)
