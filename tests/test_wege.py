import math

import pytest

import numpy as np

import baue
import wege


def test_reihenfolge_und_umgedrehte_stuecke():
    assert wege.verbinde([[1, 2, 3], [5, 4, 3], [5, 6]]) == [1, 2, 3, 4, 5, 6]


def test_hin_und_zurueck_auf_demselben_stueck():
    assert wege.verbinde([[1, 2], [2, 3], [2, 3], [2, 1]]) == [1, 2, 3, 2, 1]


def test_durcheinander_eingetragen():
    weg = wege.verbinde([[1, 2], [5, 6], [2, 5]])
    assert weg in ([1, 2, 5, 6], [6, 5, 2, 1])


def test_rundweg_durcheinander():
    weg = wege.verbinde([[1, 2], [3, 4], [2, 3], [4, 1]])
    assert weg[0] == weg[-1] and set(weg) == {1, 2, 3, 4} and len(weg) == 5


def test_luecke_und_abzweig_werden_abgelehnt():
    assert wege.verbinde([[1, 2], [3, 4]]) is None
    assert wege.verbinde([[1, 2], [2, 3], [2, 4]]) is None
    assert wege.verbinde([[1, 2, 3, 1], [4, 5, 6, 4]]) is None
    assert wege.verbinde([[1]]) is None


def test_abtasten_alle_50_meter_und_das_ziel():
    ziel = (0, 120 / 6371000 * 180 / math.pi)
    punkte = wege.abtasten([(0, 0), ziel])
    assert len(punkte) == 4 and punkte[-1] == ziel
    assert abs(wege.abstand(punkte[0], punkte[1]) - 50) < 0.01


def test_hoehenmeter_ohne_kleine_schwankungen():
    assert wege.hoehenmeter([100, 103, 100, 104]) == (0, 0)
    assert wege.hoehenmeter([100, 110, 107, 120, 100]) == (20, 20)


def test_glaetten_behaelt_start_und_ziel():
    assert wege.glaette([0, 10, 0, 10, 0, 30]) == [0, 10 / 3, 4, 10, 40 / 3, 30]
    assert wege.glaette([7]) == [7]


def test_text_wie_im_beispiel_von_google():
    assert wege.kodiere([(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]) == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"


def test_schwierigkeit():
    assert wege.schwierigkeit([({"highway": "track"}, 500)]) == (None, 0)
    assert wege.schwierigkeit([({"highway": "path"}, 500), ({"highway": "path", "sac_scale": "hiking"}, 9)]) == (1, 500)
    assert wege.schwierigkeit([({"highway": "path", "sac_scale": "hiking;alpine_hiking"}, 9)]) == (4, 0)
    assert wege.schwierigkeit([({"highway": "via_ferrata"}, 9)])[0] == 7
    assert wege.schwierigkeit([({"highway": "path", "via_ferrata_scale": "1"}, 9)])[0] == 7


def land(nr, iso, lat, lon, seite):
    """Ein Quadrat als Bundesland, die Grenze in zwei Stücken."""
    ecken = [(lat, lon), (lat, lon + seite), (lat + seite, lon + seite), (lat + seite, lon)]
    punkte = "".join(f'<node id="{nr + i}" lat="{a}" lon="{b}" version="1"/>' for i, (a, b) in enumerate(ecken))
    stueck = lambda w, ns: f'<way id="{w}" version="1">' + "".join(f'<nd ref="{nr + n}"/>' for n in ns) + "</way>"
    glieder = f'<member type="way" ref="{nr}" role="outer"/><member type="way" ref="{nr + 1}" role="outer"/>'
    return punkte, stueck(nr, [0, 1, 2]) + stueck(nr + 1, [2, 3, 0]), (
        f'<relation id="{nr}" version="1">{glieder}<tag k="boundary" v="administrative"/>'
        f'<tag k="admin_level" v="4"/><tag k="ISO3166-2" v="{iso}"/></relation>'
    )


def schreibe(datei, laender):
    datei.write_text('<osm version="0.6">' + "".join("".join(t) for t in zip(*laender)) + "</osm>")
    return [str(datei)]


def test_grenzen_mit_berlin_in_brandenburg(tmp_path, monkeypatch):
    monkeypatch.setattr(baue, "REGIONEN", {"bb": ["DE-BB", "DE-BE"], "he": ["DE-HE"]})
    datei = schreibe(tmp_path / "g.osm", [land(100, "DE-BB", 50, 8, 1), land(200, "DE-BE", 50.4, 8.4, 0.1), land(300, "DE-HE", 52, 8, 1)])
    g = baue.lies_grenzen(datei)
    assert round(g["bb"].area, 6) == 1 and g["bb"].contains(baue.shapely.Point(8.45, 50.45))
    assert not g["bb"].intersects(g["he"])


def test_unvollstaendige_grenze_bricht_ab(tmp_path, monkeypatch):
    monkeypatch.setattr(baue, "REGIONEN", {"he": ["DE-HE"]})
    datei = schreibe(tmp_path / "g.osm", [land(300, "DE-HE", 52, 8, 1)])
    text = (tmp_path / "g.osm").read_text().replace('<member type="way" ref="301" role="outer"/>', "")
    (tmp_path / "g.osm").write_text(text)
    with pytest.raises(SystemExit):
        baue.lies_grenzen(datei)


OSM = """<osm version="0.6">
<node id="1" version="1" lat="50" lon="8"/><node id="2" version="1" lat="50.01" lon="8"/>
<node id="3" version="1" lat="50.01" lon="8.01"/><node id="4" version="1" lat="50.5" lon="8.01"/>
<way id="10" version="1"><nd ref="1"/><nd ref="2"/><tag k="highway" v="path"/><tag k="sac_scale" v="demanding_mountain_hiking"/></way>
<way id="11" version="1"><nd ref="3"/><nd ref="2"/><tag k="highway" v="path"/></way>
<way id="12" version="1"><nd ref="3"/><nd ref="1"/><tag k="highway" v="track"/></way>
<relation id="20" version="1"><member type="way" ref="10" role=""/><member type="way" ref="11" role=""/><member type="way" ref="12" role=""/><member type="way" ref="99" role="alternative"/><tag k="type" v="route"/><tag k="route" v="hiking"/><tag k="name" v="Runde"/></relation>
<relation id="21" version="1"><member type="way" ref="10" role=""/><member type="way" ref="99" role=""/><tag k="type" v="route"/><tag k="route" v="foot"/><tag k="name" v="Halb im Ausland"/></relation>
<relation id="22" version="1"><member type="way" ref="10" role=""/><tag k="type" v="route"/><tag k="route" v="bicycle"/><tag k="name" v="Radweg"/></relation>
<relation id="23" version="1"><member type="way" ref="10" role=""/><tag k="type" v="route"/><tag k="route" v="hiking"/></relation>
</osm>"""


def test_ganzer_ablauf(tmp_path):
    datei = tmp_path / "x.osm"
    datei.write_text(OSM)
    zahlen = baue.Counter()
    [(weg, _)] = baue.baue_wege([str(datei)], lambda ps: [100.0] * (len(ps) - 1) + [150.0], zahlen)
    assert weg["name"] == "Runde" and weg["loop"] and weg["sac"] == 3
    assert (weg["up"], weg["down"], weg["h"]) == (50, 0, 100)
    assert weg["prof"].count(" ") == weg["m"] // 50
    assert 2800 < weg["m"] < 3200 and 700 < weg["open"] < 730
    assert zahlen["unvollstaendig"] == 1


def test_beginnt_bergauf_wenn_kein_rundweg(tmp_path):
    datei = tmp_path / "x.osm"
    datei.write_text(OSM.replace('<member type="way" ref="12" role=""/>', ""))
    berg = lambda ps: [1000 - (p[0] - 50) * 10000 for p in ps]
    [(weg, punkte)] = baue.baue_wege([str(datei)], berg, baue.Counter())
    assert not weg["loop"] and weg["up"] > 90 and weg["down"] == 0
    assert punkte[0] == (50.01, 8.01)


def test_umriss():
    assert baue.umriss(baue.shapely.box(8, 50, 9, 51)) == [wege.kodiere([(50, 9), (51, 9), (51, 8), (50, 8), (50, 9)])]


def test_weg_ueber_die_landesgrenze(tmp_path):
    """Jeder Auszug kennt nur ein Stück, zusammen ist der Weg ganz."""
    zeilen = OSM.splitlines()
    dateien = []
    for name, fehlt in (("a", 'way id="11"'), ("b", 'way id="12"')):
        (tmp_path / f"{name}.osm").write_text("\n".join(z for z in zeilen if fehlt not in z))
        dateien.append(str(tmp_path / f"{name}.osm"))
    flach = lambda ps: [100.0] * len(ps)
    assert not [w for w, _ in baue.baue_wege(dateien[:1], flach, baue.Counter())]
    assert [w["name"] for w, _ in baue.baue_wege(dateien, flach, baue.Counter())] == ["Runde"]


def test_name_aus_nummer_start_und_ziel():
    assert baue.benenne({"name": " Runde ", "ref": "7"}) == "Runde"
    assert baue.benenne({"ref": "601", "from": "Pecol", "to": "Belvedere"}) == "601: Pecol – Belvedere"
    assert baue.benenne({"ref": "601", "from": "Pecol"}) == "601"
    assert baue.benenne({}) == ""


def test_kacheln_werden_vorab_und_nur_einmal_geladen():
    geladen = []

    def lade(adresse):
        geladen.append(adresse)
        return np.full((wege.KACHEL, wege.KACHEL), 500.0)

    hoehen = baue.Hoehen(lade)
    hoehen.bereite_vor([(47.0, 11.0), (47.001, 11.001), (48.0, 12.0)])
    assert len(geladen) == 2
    assert hoehen([(47.0, 11.0), (48.0, 12.0)]) == [500, 500]
    assert len(geladen) == 2
