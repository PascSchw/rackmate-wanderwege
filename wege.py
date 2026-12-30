"""Reine Rechenlogik: aus Teilstücken einen Weg machen, Länge und Höhenmeter.

Höhenmeter und Textformat müssen zur App passen (RackMate: `ClimbCounter`,
`RouteTerrain`, `RunPath`), sonst zeigen Liste und Einzelansicht verschiedene
Zahlen.
"""

import math
from collections import defaultdict

SCHRITT_M = 50
SCHWELLE_M = 5
GLAETTEN = 2
ZOOM = 12
KACHEL = 256


def abstand(a, b):
    """Meter zwischen zwei Punkten (lat, lon)."""
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2
    h += math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * math.asin(min(1, math.sqrt(h)))


def laenge(punkte):
    return sum(abstand(a, b) for a, b in zip(punkte, punkte[1:]))


def _der_reihe_nach(stuecke):
    """Hängt die Stücke in ihrer Reihenfolge aneinander, sonst None."""
    if len(stuecke) == 1:
        return list(stuecke[0])
    weg = list(stuecke[0])
    if weg[-1] not in (stuecke[1][0], stuecke[1][-1]):
        weg.reverse()
    for stueck in stuecke[1:]:
        if stueck[0] == weg[-1]:
            weg += stueck[1:]
        elif stueck[-1] == weg[-1]:
            weg += stueck[-2::-1]
        else:
            return None
    return weg


def verbinde(stuecke):
    """Macht aus Listen von Knoten eine einzige Linie.

    None, wenn es Lücken oder Abzweige gibt. Dann ist nicht klar, wo es
    langgeht, und der Weg wird nicht vorgeschlagen.
    """
    stuecke = [s for s in stuecke if len(s) > 1]
    if not stuecke:
        return None
    weg = _der_reihe_nach(stuecke)
    if weg:
        return weg
    # Durcheinander eingetragen: eine Linie suchen, die jedes Teilstück genau
    # einmal nutzt (Hierholzer).
    nachbarn = defaultdict(list)
    kanten = set()
    for stueck in stuecke:
        for a, b in zip(stueck, stueck[1:]):
            kante = (min(a, b), max(a, b))
            if a != b and kante not in kanten:
                kanten.add(kante)
                nachbarn[a].append(b)
                nachbarn[b].append(a)
    if not kanten:
        return None
    enden = [n for n, v in nachbarn.items() if len(v) % 2]
    if len(enden) not in (0, 2):
        return None
    start = stuecke[0][0]
    if enden and start not in enden:
        start = enden[0]
    benutzt, stapel, weg = set(), [start], []
    while stapel:
        hier = stapel[-1]
        while nachbarn[hier]:
            dort = nachbarn[hier].pop()
            kante = (min(hier, dort), max(hier, dort))
            if kante not in benutzt:
                benutzt.add(kante)
                stapel.append(dort)
                break
        else:
            weg.append(stapel.pop())
    if len(benutzt) != len(kanten) or len(weg) != len(kanten) + 1:
        return None
    return weg[::-1]


def abtasten(punkte, schritt=SCHRITT_M):
    """Punkte im gleichen Abstand, dazu immer das Ziel."""
    ergebnis, gelaufen = [punkte[0]], 0.0
    for a, b in zip(punkte, punkte[1:]):
        meter = abstand(a, b)
        while meter > 0 and len(ergebnis) * schritt <= gelaufen + meter:
            t = (len(ergebnis) * schritt - gelaufen) / meter
            ergebnis.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        gelaufen += meter
    return ergebnis + [punkte[-1]]


def in_kacheln(punkt, zoom=ZOOM):
    n = 2**zoom
    x = (punkt[1] + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(punkt[0]))) / math.pi) / 2 * n
    return x, y


def hoehe_in(kachel, x, y):
    """Zwischen den vier nächsten Werten gemittelt; x und y von 0 bis 1."""
    px = min(max(x * KACHEL - 0.5, 0), KACHEL - 1)
    py = min(max(y * KACHEL - 0.5, 0), KACHEL - 1)
    links, oben = min(int(px), KACHEL - 2), min(int(py), KACHEL - 2)
    fx, fy = px - links, py - oben
    oben_ = kachel[oben][links] * (1 - fx) + kachel[oben][links + 1] * fx
    unten = kachel[oben + 1][links] * (1 - fx) + kachel[oben + 1][links + 1] * fx
    return float(oben_ * (1 - fy) + unten * fy)


def glaette(hoehen, nachbarn=GLAETTEN):
    """Mittelt über die Nachbarwerte, an den Enden über entsprechend weniger.

    Am Hang springt die grobe Höhenkarte, auch wenn der Weg flach ist."""
    ergebnis = []
    for i in range(len(hoehen)):
        n = min(nachbarn, i, len(hoehen) - 1 - i)
        teil = hoehen[i - n : i + n + 1]
        ergebnis.append(sum(teil) / len(teil))
    return ergebnis


def hoehenmeter(hoehen, schwelle=SCHWELLE_M):
    """(bergauf, bergab). Kleine Schwankungen zählen nicht."""
    auf = ab = 0.0
    richtung = 0
    tief = hoch = hoehen[0]
    for h in hoehen:
        if richtung > 0 and h > hoch:
            auf += h - hoch
            hoch = h
        elif richtung < 0 and h < tief:
            ab += tief - h
            tief = h
        elif richtung <= 0 and h - tief >= schwelle:
            auf += h - tief
            richtung, hoch = 1, h
        elif richtung >= 0 and hoch - h >= schwelle:
            ab += hoch - h
            richtung, tief = -1, h
        elif richtung == 0:
            tief, hoch = min(tief, h), max(hoch, h)
    return auf, ab


def _runde(x):
    # Wie Dart: .5 immer vom Nullpunkt weg.
    return int(math.floor(abs(x) + 0.5)) * (1 if x >= 0 else -1)


def kodiere(punkte):
    """„Encoded Polyline“ mit 5 Nachkommastellen."""
    text, alt = [], (0, 0)
    for p in punkte:
        neu = (_runde(p[0] * 1e5), _runde(p[1] * 1e5))
        for d in (neu[0] - alt[0], neu[1] - alt[1]):
            wert = -d * 2 - 1 if d < 0 else d * 2
            while wert >= 32:
                text.append(chr(wert % 32 + 32 + 63))
                wert //= 32
            text.append(chr(wert + 63))
        alt = neu
    return "".join(text)


# Wege, bei denen eine Schwierigkeit zu erwarten ist. Auf Straßen und
# Forstwegen fehlt sie zu Recht.
PFADE = {"path", "steps", "via_ferrata"}
SAC = [
    "hiking",
    "mountain_hiking",
    "demanding_mountain_hiking",
    "alpine_hiking",
    "demanding_alpine_hiking",
    "difficult_alpine_hiking",
]
KLETTERSTEIG = 7


def schwierigkeit(teile):
    """Aus [(Tags, Meter)]: (schwerster Wert 1 bis 7 oder None, Meter Pfad ohne
    Angabe). Fehlende Angaben werden nie als „leicht“ gewertet."""
    schwerster, offen = None, 0.0
    for tags, meter in teile:
        wert = None
        # Auch „mountain_hiking;hiking“ kommt vor: Es zählt der schwerere.
        for sac in tags.get("sac_scale", "").replace(" ", "").split(";"):
            if sac == "strolling":
                wert = max(wert or 0, 1)
            elif sac in SAC:
                wert = max(wert or 0, SAC.index(sac) + 1)
        if tags.get("highway") == "via_ferrata" or any(
            k.startswith("via_ferrata_scale") for k in tags
        ):
            wert = KLETTERSTEIG
        if wert is not None:
            schwerster = max(schwerster or 0, wert)
        elif tags.get("highway") in PFADE:
            offen += meter
    return schwerster, offen
