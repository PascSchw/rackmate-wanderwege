"""Baut aus OpenStreetMap-Auszügen je Region ein Paket mit Wanderwegen.

    python baue.py --osm germany.osm.pbf austria.osm.pbf --ziel pakete/

Alle Auszüge werden zusammen gelesen, damit Wege über die Landesgrenze ganz sind.
"""

import argparse
import array
import datetime
import gzip
import io
import json
import math
import pathlib
import resource
import sys
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import osmium
import shapely
from osmium.filter import IdFilter, TagFilter
from PIL import Image

import wege
from regionen import REGIONEN

KLEINSTE_REGION_KM2 = 30
KUERZESTER_M, LAENGSTER_M = 1000, 50000
# Diese Teile gehören nicht zum eigentlichen Weg.
NEBENWEGE = {"alternative", "alternate", "excursion", "approach", "connection", "link", "shortcut", "detour"}
HOEHEN = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"


def melde(text):
    """Mit Uhrzeit und Speicher, damit man im Protokoll sieht, was lange dauert."""
    gb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024**2
    print(f"{datetime.datetime.now():%H:%M:%S} {text} (höchstens {gb:.1f} GB Speicher)", flush=True)


def lies(dateien, art, *filter):
    for datei in dateien:
        leser = osmium.FileProcessor(datei, art)
        for f in filter:
            leser = leser.with_filter(f)
        yield from leser


def benenne(t):
    """Name, sonst Nummer mit Start und Ziel (in Italien üblich)."""
    name = (t.get("name") or "").strip()
    nummer = (t.get("ref") or "").strip()
    von, nach = (t.get("from") or "").strip(), (t.get("to") or "").strip()
    if name or not (nummer and von and nach):
        return name or nummer
    return f"{nummer}: {von} – {nach}"


def lies_routen(dateien):
    routen = {}
    for r in lies(dateien, osmium.osm.RELATION, TagFilter(("route", "hiking"), ("route", "foot"))):
        t = r.tags
        name = benenne(t)
        if t.get("type") != "route" or not name or t.get("state") in ("proposed", "disused"):
            continue
        ways = [m.ref for m in r.members if m.type == "w" and m.role not in NEBENWEGE]
        if ways:
            routen[r.id] = (name, ways)
    return routen


def lies_wege(dateien, ids):
    ergebnis = {}
    for w in lies(dateien, osmium.osm.WAY, IdFilter(ids)):
        tags = {sys.intern(k.k): sys.intern(k.v) for k in w.tags if k.k in ("highway", "sac_scale") or k.k.startswith("via_ferrata_scale")}
        ergebnis[w.id] = (np.array([n.ref for n in w.nodes], dtype=np.int64), tags)
    return ergebnis


class Punkte:
    """Lage aller gebrauchten Knoten, sortiert in Feldern.

    Für vier Länder sind es viele Millionen. Als `dict` bräuchten sie etwa
    zehnmal so viel Speicher.
    """

    def __init__(self, dateien, alle_wege):
        ids = np.unique(np.concatenate([np.empty(0, np.int64), *(ns for ns, _ in alle_wege.values())]))
        nummern, lat, lon = array.array("q"), array.array("d"), array.array("d")
        for n in lies(dateien, osmium.osm.NODE, IdFilter(map(int, ids))):
            if n.location.valid():
                nummern.append(n.id)
                lat.append(n.location.lat)
                lon.append(n.location.lon)
        # An den Landesgrenzen steht ein Knoten in mehreren Auszügen.
        self._ids, stellen = np.unique(np.frombuffer(nummern, np.int64), return_index=True)
        self._lat, self._lon = np.frombuffer(lat)[stellen], np.frombuffer(lon)[stellen]

    def __len__(self):
        return len(self._ids)

    def nimm(self, ids):
        """Die bekannten dieser Knoten als `{Nummer: (lat, lon)}`."""
        if not len(ids) or not len(self):
            return {}
        i = np.minimum(np.searchsorted(self._ids, ids), len(self) - 1)
        i = i[self._ids[i] == ids]
        return dict(zip(self._ids[i].tolist(), zip(self._lat[i].tolist(), self._lon[i].tolist())))


def lies_grenzen(dateien):
    """Setzt die Regionen aus ihren Grenzlinien in OpenStreetMap zusammen."""
    teile = {iso: k for k, isos in REGIONEN.items() for iso in isos}
    linien = {k: set() for k in REGIONEN}
    for r in lies(dateien, osmium.osm.RELATION, TagFilter(("boundary", "administrative"))):
        # Ebene 6 sind Südtirol und Trentino.
        if r.tags.get("admin_level") in ("4", "6") and r.tags.get("ISO3166-2") in teile:
            linien[teile[r.tags["ISO3166-2"]]].update(m.ref for m in r.members if m.type == "w")
    alle_wege = lies_wege(dateien, set().union(*linien.values()))
    alle_punkte = Punkte(dateien, alle_wege)
    ergebnis = {}
    for k, ids in linien.items():
        stuecke = []
        for w in ids & alle_wege.keys():
            punkte = alle_punkte.nimm(alle_wege[w][0])
            stuecke.append([punkte[n][::-1] for n in alle_wege[w][0].tolist() if n in punkte])
        flaechen = shapely.polygonize([shapely.LineString(s) for s in stuecke if len(s) > 1])
        g = ergebnis[k] = shapely.union_all(shapely.get_parts(flaechen))
        km2 = 0 if g.is_empty else g.area * 111.3**2 * math.cos(math.radians(g.centroid.y))
        print(f"Grenze {k}: {km2:.0f} km², {len(ids) - len(stuecke)} Stücke fehlen", flush=True)
        # Fehlt ein Stück der Grenze, bleiben höchstens Inseln übrig.
        if km2 < KLEINSTE_REGION_KM2:
            raise SystemExit(f"Grenze unvollständig: {k}")
    return ergebnis


def umriss(flaeche):
    """Grob vereinfacht. Damit schlägt die App eine Region vor, ohne den
    Standort zu verschicken."""
    teile = shapely.get_parts(flaeche.simplify(0.02))
    return [wege.kodiere([(lat, lon) for lon, lat in t.exterior.coords]) for t in teile if t.area > 0.01]


def lade_kachel(adresse):
    for versuch in range(4):
        try:
            with urllib.request.urlopen(adresse, timeout=30) as antwort:
                bild = Image.open(io.BytesIO(antwort.read())).convert("RGB")
            p = np.asarray(bild, dtype=np.float32)
            if p.shape != (wege.KACHEL, wege.KACHEL, 3):
                raise ValueError("Unerwartete Größe")
            return p[..., 0] * 256 + p[..., 1] + p[..., 2] / 256 - 32768
        except (OSError, ValueError):
            if versuch == 3:
                raise
            time.sleep(2**versuch)


class Hoehen:
    """Lädt Höhen und behält nur die zuletzt gebrauchten im Speicher."""

    def __init__(self, lade=lade_kachel, behalte=3000):
        self._lade, self._behalte, self._kacheln = lade, behalte, {}

    def bereite_vor(self, punkte):
        """Lädt die Kacheln vieler Wege gleichzeitig, einzeln wartet man lange."""
        self._hole({(int(x), int(y)) for x, y in map(wege.in_kacheln, punkte)})

    def _hole(self, noetig):
        fehlt = [k for k in noetig if k not in self._kacheln]
        if fehlt:
            with ThreadPoolExecutor(32) as pool:
                neu = pool.map(lambda k: self._lade(HOEHEN.format(z=wege.ZOOM, x=k[0], y=k[1])), fehlt)
                self._kacheln.update(zip(fehlt, neu))

    def __call__(self, punkte):
        orte = [wege.in_kacheln(p) for p in punkte]
        self._hole({(int(x), int(y)) for x, y in orte})
        werte = [wege.hoehe_in(self._kacheln[int(x), int(y)], x % 1, y % 1) for x, y in orte]
        while len(self._kacheln) > self._behalte:
            del self._kacheln[next(iter(self._kacheln))]
        return werte


def baue_wege(dateien, hoehen, zahlen, bereite_vor=lambda punkte: None):
    routen = lies_routen(dateien)
    zahlen["routen"] = len(routen)
    alle_wege = lies_wege(dateien, {w for _, ws in routen.values() for w in ws})
    alle_punkte = Punkte(dateien, alle_wege)
    melde(f"{len(routen)} Routen, {len(alle_wege)} Teilstücke, {len(alle_punkte)} Punkte gelesen")

    def gegend(eintrag):
        # Benachbarte Wege nacheinander, sonst lädt jede Höhenkachel mehrmals.
        nr, (_, ids) = eintrag
        anfang = next((alle_wege[w][0][:1] for w in ids if w in alle_wege), [])
        lat, lon = next(iter(alle_punkte.nimm(anfang).values()), (0, 0))
        return int(lat * 4), int(lon * 4), nr

    def raster(ids):
        """Ein Punkt je Kästchen von etwa einem Kilometer, das der Weg berührt."""
        ids = [alle_wege[w][0] for w in ids if w in alle_wege]
        orte = {(round(a, 2), round(b, 2)) for a, b in alle_punkte.nimm(np.concatenate(ids)).values()} if ids else ()
        breit = max((a for a, _ in orte), default=0) - min((a for a, _ in orte), default=0)
        hoch = max((b for _, b in orte), default=0) - min((b for _, b in orte), default=0)
        # Fernwege sind zu lang und werden gar nicht berechnet.
        return orte if breit < 0.5 and hoch < 0.7 else ()

    reihe = sorted(routen.items(), key=gegend)
    for stelle, (nr, (name, ids)) in enumerate(reihe):
        if stelle % 200 == 0:
            bereite_vor({p for _, (_, i) in reihe[stelle : stelle + 200] for p in raster(i)})
        teile = [(alle_wege[w][0].tolist(), alle_wege[w][1]) for w in ids if w in alle_wege]
        knoten = {n for ns, _ in teile for n in ns}
        punkte = alle_punkte.nimm(np.fromiter(knoten, np.int64, len(knoten)))
        if len(teile) < len(ids) or len(punkte) < len(knoten):
            zahlen["unvollstaendig"] += 1  # meist jenseits der Grenze
            continue
        linie = wege.verbinde([ns for ns, _ in teile])
        if linie is None:
            zahlen["luecke_oder_abzweig"] += 1
            continue
        weg = [punkte[n] for n in linie]
        meter = wege.laenge(weg)
        if not KUERZESTER_M <= meter <= LAENGSTER_M:
            zahlen["zu_kurz_oder_lang"] += 1
            continue
        sac, offen = wege.schwierigkeit(
            [(tags, wege.laenge([punkte[n] for n in ns])) for ns, tags in teile]
        )
        # Auf 5 Stellen gerundet wie im Text, damit die App dasselbe berechnet.
        weg = [(round(a, 5), round(b, 5)) for a, b in weg]
        rund = linie[0] == linie[-1]
        hoch = wege.glaette(hoehen(wege.abtasten(weg)))
        auf, ab = wege.hoehenmeter(hoch)
        if ab > auf and not rund:
            # Die Richtung in OpenStreetMap ist meist Zufall. Bergauf zu starten
            # ist der Normalfall, und die Höhenmeter sind sonst irreführend.
            weg.reverse()
            hoch = wege.glaette(hoehen(wege.abtasten(weg)))
            auf, ab = wege.hoehenmeter(hoch)
        zahlen["fertig"] += 1
        if zahlen["fertig"] % 5000 == 0:
            melde(f"{zahlen['fertig']} Wege fertig")
        yield {
            "id": nr,
            "name": name[:120],
            "m": round(meter),
            "up": round(auf),
            "down": round(ab),
            "loop": rund,
            "sac": sac,
            "open": round(offen),
            "h": round(hoch[0], 1),
            # Wie `RunProfile` in der App: alle 50 m, Dezimeter über dem Start.
            "prof": " ".join(str(round((h - hoch[0]) * 10)) for h in hoch[:-1]),
            "path": wege.kodiere(weg),
        }, weg


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--osm", required=True, nargs="+")
    p.add_argument("--ziel", required=True, type=pathlib.Path)
    a = p.parse_args()
    a.ziel.mkdir(parents=True, exist_ok=True)
    grenzen = lies_grenzen(a.osm)
    for g in grenzen.values():
        shapely.prepare(g)
    heute = datetime.date.today().isoformat()
    # Der älteste Auszug zählt.
    stand = min((osmium.io.Reader(o).header().get("osmosis_replication_timestamp") or heute)[:10] for o in a.osm)
    hoehen = Hoehen()
    zahlen, pakete = Counter(), {k: [] for k in REGIONEN}
    melde("Grenzen fertig")
    for eintrag, weg in baue_wege(a.osm, hoehen, zahlen, hoehen.bereite_vor):
        linie = shapely.LineString([(lon, lat) for lat, lon in weg])
        for k, g in grenzen.items():
            if g.intersects(linie):
                pakete[k].append(eintrag)
    uebersicht = {}
    for k, eintraege in pakete.items():
        eintraege.sort(key=lambda e: e["id"])
        inhalt = {"version": 1, "date": stand, "license": "ODbL 1.0, © OpenStreetMap contributors", "trails": eintraege}
        roh = json.dumps(inhalt, ensure_ascii=False, separators=(",", ":")).encode()
        gepackt = gzip.compress(roh, 9, mtime=0)
        (a.ziel / f"{k}.json.gz").write_bytes(gepackt)
        uebersicht[k] = {"trails": len(eintraege), "bytes": len(gepackt), "outline": umriss(grenzen[k])}
    index = {"version": 1, "date": stand, "regions": uebersicht}
    (a.ziel / "index.json").write_text(json.dumps(index, indent=1) + "\n")
    print(json.dumps({"zahlen": zahlen, "wege": {k: (u["trails"], u["bytes"]) for k, u in uebersicht.items()}}, indent=1))
    # Lieber beim alten Stand bleiben, als leere Pakete zu veröffentlichen.
    leer = [k for k, u in uebersicht.items() if u["trails"] == 0]
    if leer:
        raise SystemExit(f"Keine Wege in: {', '.join(leer)}")


if __name__ == "__main__":
    main()
