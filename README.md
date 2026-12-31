# Wanderwege für RackMate

Hier entstehen die Wanderweg-Pakete für die App RackMate: markierte Wanderwege aus
[OpenStreetMap](https://www.openstreetmap.org), ein Paket pro Region in
Deutschland, Österreich, der Schweiz und Italien, jeden Monat neu. Welche Regionen es gibt, steht in
[`regionen.py`](regionen.py). Berlin steckt im Paket von Brandenburg, Bremen in dem von Niedersachsen.
Wege über eine Grenze stehen in den Paketen auf beiden Seiten.

Die fertigen Dateien liegen im [Release „daten“](../../releases/tag/daten).

## Was drinsteht

Wege von 1 bis 50 km Länge mit Namen, ohne Lücken und ohne Abzweige. Pro Weg:

| Feld | Bedeutung |
|---|---|
| `id` | Nummer der Relation in OpenStreetMap |
| `name` | Name des Wegs |
| `m` | Länge in Metern |
| `up`, `down` | Meter bergauf und bergab. Wege, die kein Rundweg sind, beginnen immer so, dass es mehr bergauf geht |
| `loop` | Rundweg |
| `sac` | Schwerste Stelle: 1 bis 6 wie `sac_scale` (T1 bis T6), 7 = Klettersteig, `null` = nicht eingetragen |
| `open` | Meter auf Pfaden ohne eingetragene Schwierigkeit |
| `h` | Höhe des Starts über dem Meer |
| `prof` | Höhenprofil: alle 50 m die Höhe über dem Start in Dezimetern |
| `path` | Verlauf als „Encoded Polyline“ mit 5 Nachkommastellen |

Die Angaben können falsch oder veraltet sein. Vor Ort gelten die Schilder und Sperrungen.

## Quellen und Lizenz

- Wege: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), Auszüge von
  [Geofabrik](https://download.geofabrik.de), ersatzweise von
  [OpenStreetMap Frankreich](https://download.openstreetmap.fr). Die Pakete stehen unter der
  [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/).
- Höhen: [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/), mit
  [diesen Quellen](https://github.com/tilezen/joerd/blob/master/docs/attribution.md),
  darunter © offene Daten Österreichs – Digitales Geländemodell (DGM) Österreich.

## Selbst bauen

```bash
python3 -m venv venv && venv/bin/pip install -r requirements.txt
venv/bin/python -m pytest
venv/bin/python baue.py --osm germany.osm.pbf austria.osm.pbf --ziel pakete
```

Zum Ausprobieren die Regionen in `regionen.py` kürzen: Jede dort genannte Region braucht ihren Auszug.
