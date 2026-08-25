# Process-Mining-Tool for Consulting

Rekonstruiert aus einem Event-Log den **tatsächlich gelebten** Prozess und rechnet
die Grundkennzahlen — also das, was in der Diagnosephase sonst von Hand aus
Systemexporten zusammengesucht wird.

**Stand: Phase 1 (Grundgerüst) — fertig und getestet.**

## Schnellstart

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows;  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

python -m src.main                          # Demo-Lauf gegen tests/testdaten.csv
python -m src.main data/mein_log.csv        # eigenes Log
python -m pytest                            # Tests
```

Das Tool selbst braucht **keine externen Pakete** — nur die Standardbibliothek.
`pytest` wird ausschließlich für die Tests installiert.

### CLI-Optionen

| Option | Wirkung |
|---|---|
| `input` | CSV mit `case_id, activity, timestamp` (Default: `tests/testdaten.csv`) |
| `-o`, `--output-dir` | Zielordner für den Report (Default: `output/`) |
| `--keep-duplicates` | exakte Duplikatzeilen als eigene Events behalten statt zu entfernen |
| `--top N` | Anzahl der Übergänge im Report (Default: 10) |
| `-q`, `--quiet` | Report nur in Dateien schreiben, nicht auf die Konsole |

Exitcodes: `0` Erfolg · `1` Log unbrauchbar (fehlt, leer, falsche Spalten) ·
`2` DFG-Selbsttest fehlgeschlagen.

## Eingabeformat

CSV mit fester Spaltenstruktur (Reihenfolge egal, Namen nicht):

```csv
case_id,activity,timestamp
C1,Antrag eingegangen,2024-01-08T09:00:00
C1,Pruefung,2024-01-08T11:30:00
```

Ein **Case** ist die nach `timestamp` aufsteigend sortierte Liste aller Events mit
derselben `case_id`. Zeitstempel: ISO 8601 (auch mit Zeitzone oder `Z`) sowie
`YYYY-MM-DD HH:MM[:SS]` und `DD.MM.YYYY HH:MM[:SS]`. Zeitzonenbehaftete Angaben
werden nach UTC normalisiert, damit gemischte Logs vergleichbar bleiben.

## Ausgabe

Nach `output/`:

| Datei | Inhalt |
|---|---|
| `report.txt` | Lesbarer Gesamtreport: Mengengerüst, Selbsttest, Top-Übergänge, Start-/Endaktivitäten, Dauerverteilung, Cases im Detail, alle Validierungsbefunde |
| `transitions.csv` | Kantenliste `from_activity, to_activity, count` — der DFG zur Weiterverarbeitung |
| `cases.csv` | je Case: Eventanzahl, Start, Ende, Dauer in Sekunden |
| `validation_issues.csv` | jeder Befund mit Regel, Zeilennummer und Klartext |

## Validierungsregeln

Jede Meldung nennt die **physische Zeilennummer** der CSV-Datei.

| Regel | Prüfung | Konsequenz |
|---|---|---|
| V01 | Zeitstempel parsebar | Zeile fällt aus der Analyse, wird ausgewiesen |
| V02 | Events eines Case chronologisch | Zeile bleibt, wird umsortiert, Befund wird ausgewiesen |
| V03 | `case_id` und `activity` nicht leer | Zeile fällt aus der Analyse, wird ausgewiesen |
| V04 | exakte Duplikatzeilen | gezählt und gemeldet; entfernt (Default) oder behalten (`--keep-duplicates`) |
| V05 | Cases mit nur einem Event | Case bleibt erhalten, wird separat gezählt |

Ungültige Zeilen werden **gesammelt und ausgewiesen, nie stillschweigend
verworfen** — sonst verschwindet die Datenqualität aus dem Ergebnis.

## Der DFG-Selbsttest

Der Directly-Follows-Graph zählt für jedes Paar direkt aufeinanderfolgender
Aktivitäten: `DFG[(A, B)] += 1`. Er ist das automatisch erzeugte Prozessdiagramm.

Ein Case mit *n* Events hat genau *n−1* Übergänge. Über alle Cases summiert muss
deshalb gelten:

```
Summe aller Kantenhäufigkeiten == Anzahl gültiger Events − Anzahl Cases
```

Geht die Rechnung nicht auf, ist ein Case falsch sortiert oder ein Event verloren
gegangen. Der Check läuft bei **jedem** Lauf und bricht bei Abweichung mit
Exitcode 2 ab — bewusst als `raise`, nicht als `assert`, weil `assert` unter
`python -O` entfernt würde.

## Tests

```bash
python -m pytest
```

75 Tests, Datengrundlage ist **ausschließlich** `tests/testdaten.csv`: eine kleine,
handgeschriebene Datei mit bewusst eingebauten Fehlern und dokumentiertem
Sollergebnis (siehe `tests/testdaten_README.md`).

> Tests laufen nie gegen einen großen, echten Datensatz. Ändert sich eine volatile
> Datei, ändert sich das Sollergebnis mit — der Test misst dann nichts mehr und
> eine Test-Lücke bleibt unentdeckt.

## Projektstruktur

```
├── data/                       # Rohdaten (nicht versioniert)
├── src/
│   ├── ingest.py               # Einlesen & Validierung V01–V05
│   ├── discovery.py            # Directly-Follows-Graph + Selbsttest
│   ├── metrics.py              # Case-Dauer, Events je Case, Verteilungen
│   └── main.py                 # Orchestrierung, CLI, Report
├── tests/
│   ├── testdaten.csv           # feste Referenzdatei
│   ├── testdaten_README.md     # Zeilenprotokoll + Sollergebnis
│   └── test_*.py
├── output/                     # generierte Reports (nicht versioniert)
└── requirements.txt
```

## Noch nicht enthalten

Bewusst Phase 2 und 3 vorbehalten:

- **Phase 2** — Spalten-Mapping statt fester Namen, XES-Import, Variantenerkennung
  (Happy Path), Anomalien: Rework, Wartezeit-Ausreißer über dem 90. Perzentil,
  seltene Pfade unter 1 % der Fälle
- **Phase 3** — Prozesslandkarte mit graphviz, Kantendicke nach Häufigkeit,
  Ampel-Farbcodierung nach Wartezeit, Variantenvergleich gegen den Happy Path
