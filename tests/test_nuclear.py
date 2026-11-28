import pytest

from figgleton import nuclear


def test_element_table_complete():
    assert len(nuclear.ELEMENTS) == 118
    assert nuclear.symbol(1) == "H"
    assert nuclear.symbol(92) == "U"
    assert nuclear.symbol(118) == "Og"
    assert nuclear.symbol("cf") == "Cf"
    assert nuclear.charge("Pu") == 94


@pytest.mark.parametrize("sid, parsed", [
    ("u235_induced", ("U", "235", "", False)),
    ("am242m_induced", ("Am", "242", "m", False)),
    ("Cf252sf", ("Cf", "252", "", True)),
    ("U238sf", ("U", "238", "", True)),
    ("U-235", ("U", "235", "", False)),
    ("235U", ("U", "235", "", False)),
    ("Pu-240", ("Pu", "240", "", False)),
    ("th232_induced", ("Th", "232", "", False)),
])
def test_parse(sid, parsed):
    assert nuclear.parse(sid) == parsed


def test_parse_rejects_unknown():
    with pytest.raises(ValueError):
        nuclear.parse("xx999_induced")
    with pytest.raises(ValueError):
        nuclear.parse("hello")


def test_labels_match_freya_rules():
    assert nuclear.nuclide("U", 235) == "$^{235}$U"
    assert nuclear.nuclide(95, 242, "m") == "$^{242m}$Am"
    assert nuclear.system("u235_induced") == "$^{235}$U(n,f)"
    assert nuclear.system("u235_induced", 2.53e-8) == r"$^{235}$U($n_\mathrm{th}$,f)"
    assert nuclear.system("u235_induced", 0.5) == "$^{235}$U(n,f)"
    assert nuclear.system("Cf252sf", 2.53e-8) == "$^{252}$Cf(sf)"
    assert nuclear.system("am242m_induced") == "$^{242m}$Am(n,f)"
    assert nuclear.target("u235_induced") == "$^{235}$U"
    assert nuclear.target("Pu240sf") == "$^{240}$Pu(sf)"


def test_ids_and_energy():
    assert nuclear.za("pu239_induced") == 94239
    assert nuclear.za("Cf252sf") == 98252
    assert nuclear.system_id(92235, False) == "u235_induced"
    assert nuclear.system_id(98252, True) == "Cf252sf"
    assert nuclear.compound_a("u235_induced") == 236
    assert nuclear.compound_a("Cf252sf") == 252
    assert nuclear.energy(2.53e-8) == "thermal"
    assert nuclear.energy(14.0) == "14"


def test_cite():
    assert nuclear.cite("J. W. Boldeman and M. G. Hines, Nucl. Sci. Eng. 91, 114 (1985)") == "Boldeman & Hines 1985"
    assert nuclear.cite("Smith et al., Phys. Rev. C 1, 2 (2001)") == "Smith 2001"
    assert nuclear.cite("Holden 1988") == "Holden 1988"
