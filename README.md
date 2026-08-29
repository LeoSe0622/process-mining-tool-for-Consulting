# Entstehung

Spezifikation, Phasenplanung und Abnahme stammen von mir: Ich habe je Phase die Sollergebnisse definiert und Implementierungen gegen diese Kriterien angenommen oder verworfen. Geschrieben wurde der Code KI-unterstützt. Die 366 Tests sind dabei das Abnahmekriterium und nicht die Dekoration: Was sie nicht abdeckt, gilt als nicht fertig.





# Process-Mining-Tool for Consulting

Rekonstruiert aus einem Event-Log den **tatsächlich gelebten** Prozess, rechnet die
Kennzahlen, markiert die Stellen, die erklärungsbedürftig sind, und zeichnet daraus
eine Prozesslandkarte — also das, was in der Diagnosephase sonst von Hand aus
Systemexporten zusammengesucht wird.

**Stand: Phase 1–4 vollständig — fertig und getestet.**

## Schnellstart

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows;  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

python -m src.webapp                        # Weboberfläche (öffnet den Browser)
python -m src.main                          # Kommandozeile, Demo gegen tests/testdaten.csv
python -m src.main data/mein_log.csv        # Kommandozeile, eigenes Log
python -m pytest                            # Tests
```

Zwei gleichwertige Einstiegspunkte auf **derselben** Pipeline:

| | Aufruf | wofür |
|---|---|---|
| **Weboberfläche** | `python -m src.webapp` | Datei hineinziehen, alles auf einer Seite ansehen |
| **Kommandozeile** | `python -m src.main …` | Skripte, Automatisierung, alle Stellschrauben |

Beide schreiben dieselben Dateien nach `output/` — die Weboberfläche zeigt sie
zusätzlich im Browser an.

**Das Tool hat keine Laufzeit-Abhängigkeiten.** Alles läuft auf der
Standardbibliothek — auch die Bilder. DOT und SVG sind Textformate, die das Tool
selbst schreibt, Layout-Berechnung inklusive (`src/svgexport.py`). Es wird
**kein Graphviz** benötigt, weder als Python-Paket noch als Systemprogramm.
`pip install -r requirements.txt` holt nur `pytest` für die Tests.

Zu jedem Bild entsteht zusätzlich eine `.dot`-Datei. Die braucht das Tool nicht,
sie ist ein offenes Austauschformat: wer Graphviz einsetzt, kann sie
weiterverwenden (`dot -Tsvg output/prozesslandkarte.dot -o karte.svg`) oder in
einen Online-Viewer einfügen.

### CLI-Optionen

| Option | Wirkung |
|---|---|
| `input` | CSV mit den Rollen case_id, activity, timestamp (Default: `tests/testdaten.csv`) |
| `-o`, `--output-dir` | Zielordner für den Report (Default: `output/`) |
| `--map ROLLE=SPALTE` | Quellspalte für eine Rolle, mehrfach angebbar |
| `--mapping-preset {default,xes}` | vorgefertigtes Mapping |
| `--no-auto-map` | keine automatische Spaltenerkennung |
| `--delimiter` | CSV-Trennzeichen (Default: aus der Kopfzeile erkannt) |
| `--encoding` | Kodierung (Default: utf-8, sonst cp1252) |
| `--keep-duplicates` | exakte Duplikatzeilen als eigene Events behalten |
| `--top N` | Anzahl Übergänge/Varianten im Report (Default: 10) |
| `--percentile P` | Perzentil für Wartezeit-Ausreißer (Default: 90) |
| `--min-observations N` | ab wie vielen Beobachtungen eine Kante bewertet wird (Default: 5) |
| `--rare-threshold A` | Anteil, unter dem eine Kante als seltener Pfad gilt (Default: 0.01) |
| `--no-graphics` | keine Prozesslandkarte und keinen Variantenvergleich erzeugen |
| `--variant-graphs N` | Anzahl Abweichungen neben dem Happy Path (Default: 3) |
| `-q`, `--quiet` | Report nur in Dateien schreiben, nicht auf die Konsole |

Exitcodes: `0` Erfolg · `1` Log unbrauchbar · `2` Selbsttest fehlgeschlagen ·
`3` Konfigurationsfehler.

## Eingabeformat

Drei Rollen — `case_id`, `activity`, `timestamp`. **Wie die Spalten heißen, ist frei.**

```csv
case_id,activity,timestamp
C1,Antrag eingegangen,2024-01-08T09:00:00
C1,Pruefung,2024-01-08T11:30:00
```

Ein **Case** ist die nach `timestamp` aufsteigend sortierte Liste aller Events mit
derselben `case_id`.

**Spalten-Mapping.** Die Auflösung geht der Reihe nach: explizite Angabe →
Preset → automatische Erkennung über bekannte Alias-Namen → Standardnamen. Das
tatsächlich verwendete Mapping steht immer im Reportkopf, nichts passiert
stillschweigend. Bei zwei plausiblen Kandidaten für dieselbe Rolle bricht das Tool
ab, statt zu raten.

```bash
python -m src.main export.csv --mapping-preset xes
python -m src.main export.csv --map case_id="Case ID" --map activity="concept:name"
```

Erkannt werden u. a. `case:concept:name` / `concept:name` / `time:timestamp` (XES),
`Fallnummer`, `Aktivität`, `Zeitstempel`, `Vorgangsnummer`, `Schritt`, `Datum`.

**Trennzeichen** (`,` `;` Tab `|`) und **Kodierung** (UTF-8, sonst cp1252) werden
automatisch erkannt — ein Excel-Export mit Semikolon und deutschen Umlauten läuft
ohne Zutun durch.

**Zeitstempel:** ISO 8601 (auch mit Zeitzone oder `Z`) sowie `YYYY-MM-DD HH:MM[:SS]`
und `DD.MM.YYYY HH:MM[:SS]`. Zeitzonen werden nach UTC normalisiert. Mehrdeutige
Formate wie `03/04/2024` werden **abgelehnt** (V01), statt zwischen US- und
EU-Lesart zu raten.

## Ausgabe

Nach `output/`:

| Datei | Inhalt |
|---|---|
| `report.txt` | Gesamtreport: Mengengerüst, Selbsttests, Top-Übergänge, Start/Ende, Dauerverteilung, Varianten, Rework, Wartezeit-Ausreißer, seltene Pfade, Cases, Befunde |
| `transitions.csv` | Kantenliste `from_activity, to_activity, count` |
| `cases.csv` | je Case: Eventanzahl, Start, Ende, Dauer |
| `variants.csv` | je Variante: Rang, Fallzahl, Anteil, Länge, Sequenz, Fälle |
| `rework.csv` | je Aktivität: betroffene Fälle und Rücksprünge |
| `waiting_times.csv` | je Kante: n, Min/Median/⌀/Max, Schwelle, Ausreißerzahl |
| `waiting_time_outliers.csv` | jeder Ausreißer mit Case und Quellzeilen |
| `rare_paths.csv` | seltene Kanten mit Fallabdeckung |
| `validation_issues.csv` | jeder Befund mit Regel, Zeilennummer und Klartext |
| `prozesslandkarte.svg` / `.dot` | Prozesslandkarte |
| `varianten_vergleich.svg` / `.dot` | Happy Path und die drei häufigsten Abweichungen |

Die SVGs öffnen Sie mit jedem Browser (Doppelklick genügt) — sie sind skalierbar
und lassen sich direkt in eine Präsentation ziehen. Wenn Sie ein Pixelbild
brauchen: im Browser öffnen und als PNG speichern, oder das SVG in PowerPoint
einfügen (dort ist es sogar in Formen zerlegbar).

## Validierungsregeln

Jede Meldung nennt die **physische Zeilennummer** der CSV-Datei.

| Regel | Prüfung | Konsequenz |
|---|---|---|
| V01 | Zeitstempel parsebar | Zeile fällt aus der Analyse |
| V02 | Events eines Case chronologisch | Zeile bleibt, wird umsortiert |
| V03 | `case_id` und `activity` nicht leer | Zeile fällt aus der Analyse |
| V04 | exakte Duplikatzeilen | gezählt; entfernt (Default) oder behalten |
| V05 | Cases mit nur einem Event | Case bleibt, wird separat gezählt |
| V06 | Zeile hat die erwartete Spaltenanzahl | Zeile fällt aus der Analyse |
| V07 | Aktivitätsnamen, die nur in der Schreibweise abweichen | Warnung, **keine** automatische Zusammenführung |
| V08 | identische Zeitstempel innerhalb eines Case | Warnung: Reihenfolge ist nicht durch Daten belegt |

Ungültige Zeilen werden **gesammelt und ausgewiesen, nie stillschweigend
verworfen** — sonst verschwindet die Datenqualität aus dem Ergebnis.

## Analysen

**Directly-Follows-Graph.** Für jedes Paar direkt aufeinanderfolgender
Aktivitäten: `DFG[(A, B)] += 1`. Das ist das automatisch erzeugte Prozessdiagramm.

**Varianten.** Die Aktivitätsfolge jedes Case wird als Tupel gebildet; identische
Folgen werden gruppiert und gezählt. Die häufigste ist der **Happy Path**. Ist eine
weitere Variante gleich häufig, sagt der Report das ausdrücklich, statt eine
willkürliche Auswahl als Ergebnis auszugeben.

**Rework.** Eine Aktivität, die im selben Fall erneut vorkommt, ohne direkt
hintereinander zu stehen. Direkte Wiederholungen (`A → A`) sind ausdrücklich
**kein** Rework — sie sind ein Statuswechsel oder eine Doppelerfassung, keine Schleife.

**Wartezeit-Ausreißer.** Pro Kante die Verteilung der Zeitdifferenzen, Ausreißer
sind Werte über dem 90. Perzentil *dieser Kante*. Perzentil statt Durchschnitt,
weil ein einzelner Extremfall den Durchschnitt so weit verzieht, dass er hinterher
niemanden mehr als Ausreißer erkennt. Kanten mit weniger als 5 Beobachtungen
werden als „nicht bewertbar" ausgewiesen, nicht als unauffällig: bei drei Werten
ist das 90. Perzentil praktisch das Maximum, man würde per Konstruktion immer
einen „Ausreißer" finden.

**Seltene Pfade.** Kanten, die in weniger als 1 % der **Fälle** vorkommen —
gemessen in Fällen, nicht in Häufigkeiten. Eine Kante, die in einem einzigen Fall
fünfmal auftritt, ist ein Sonderweg dieses Falls und kein verbreiteter Pfad.
Hinweis zur Arithmetik: unter 101 Fällen kann keine Kante die 1-%-Schwelle
unterschreiten; der Report weist das aus, statt „kein Befund" unkommentiert zu lassen.

## Weboberfläche

```bash
python -m src.webapp                    # Port 8420, öffnet den Browser
python -m src.webapp --port 9000        # anderer Port
python -m src.webapp --no-browser       # ohne Browser zu öffnen
```

Der Server lauscht ausschließlich auf `127.0.0.1` — nichts verlässt den Rechner,
und niemand im Netzwerk kann darauf zugreifen. Er läuft, bis Sie ihn mit **Strg+C**
beenden; mehrere Analysen nacheinander sind ohne Neustart möglich.

| Route | Zweck |
|---|---|
| `/` | Ablagefläche zum Hineinziehen + Eingabefeld für einen Pfad |
| `POST /upload?name=…` | nimmt eine hineingezogene Datei entgegen |
| `/analyze?path=…` | führt die Analyse aus und zeigt alles auf einer Seite |
| `/download/<datei>` | liefert eine Datei aus `output/` |

**Drag & Drop.** Eine CSV aus einem beliebigen Ordner auf die Fläche ziehen (oder
darauf klicken und im Dialog auswählen) — die Analyse startet sofort. Die Datei
wird in einen temporären Ordner gelegt, der beim Beenden des Servers wieder
verschwindet; das Original bleibt unberührt. Erlaubt sind `.csv`, `.log`, `.tsv`
und `.txt` bis 64 MB; größere Logs laufen über das Pfadfeld, das ohne
JavaScript funktioniert.

Der Browser schickt dabei den reinen Dateiinhalt im Anfragerumpf — kein
Multipart. Das erspart einen eigenen Parser (`cgi` ist seit Python 3.13 aus der
Standardbibliothek entfernt) und macht die Prüfung überschaubar: Länge, Endung,
Name. Der Server antwortet nur mit dem Ablagepfad, danach ruft die Seite die
gewohnte Adresse `/analyze` auf — die Ergebnisseite bleibt also eine normale URL
mit funktionierender Zurück-Taste.

Die Ergebnisseite enthält Mengengerüst, Selbsttest, Übergänge, Varianten, Rework,
Wartezeit-Ausreißer, seltene Pfade, Fälle und Validierungsbefunde als Tabellen —
dieselben Zahlen wie `report.txt` — dazu **beide Prozessbilder direkt eingebettet**
und Download-Links für jede erzeugte Datei.

**Sicherheit.** `/download/` liefert nur Dateien, die tatsächlich in `output/`
liegen. Der Dateiname wird zuerst dekodiert, dann auf Pfadtrenner und `..` geprüft
und muss anschließend exakt in der Liste der vorhandenen Dateien stehen — eine
Whitelist, kein Filter. Ein Ausbruch aus dem Ordner ist damit auch über kodierte
Zeichen nicht möglich.

Beim Hochladen gilt dieselbe Linie: vom gemeldeten Namen bleibt nur der
Basisname übrig (ein mitgeschickter Pfad wird abgeschnitten), die Endung muss in
der Positivliste stehen, und übrige Zeichen werden auf einen harmlosen Vorrat
beschränkt. Abgelegt wird ausschließlich im temporären Ablageordner.

Bedienfehler (Pfad existiert nicht, Spalten nicht erkannt) erscheinen als
verständliche Meldung auf derselben Seite, nie als Python-Traceback.

## Visueller Report

**Prozesslandkarte** (`prozesslandkarte.svg`). Knoten sind Aktivitäten, Kanten die
DFG-Übergänge. Die Kantendicke ist proportional zur Häufigkeit (1–6, bezogen auf die
häufigste Kante), die Beschriftung zeigt Anzahl und Ø-Wartezeit. Startaktivitäten
sind hellblau gefüllt, Endaktivitäten haben einen doppelten Rand — eine Aktivität,
die beides ist, bekommt beides. Eine Legende im Bild erklärt die Farben.

Die **Ampel** je Kante, in dieser Prüfreihenfolge:

| Farbe | Bedingung |
|---|---|
| **grau** | weniger als `--min-observations` Beobachtungen — nicht bewertbar |
| **rot** | die Kante enthält mindestens einen Wartezeit-Ausreißer über ihrer 90.-Perzentil-Schwelle |
| **grün** | der Median der Kante liegt unter dem Median **aller** Wartezeiten des Logs |
| **gelb** | alles dazwischen |

Grau steht bewusst vorn: eine Kante, die in Phase 2 gar nicht bewertet wurde, darf
im Bild nicht als unauffällig erscheinen. Rot schlägt die Medianbetrachtung — eine
Kante mit einem Extremfall ist auffällig, auch wenn sie im Mittel schnell läuft.

**Variantenvergleich** (`varianten_vergleich.svg`). Der Happy Path steht links als
eigener Graph mit grünem Rahmen, daneben die drei nächsthäufigsten Varianten. Ein
Schritt, den eine Variante zusätzlich hat, ist **orange** hervorgehoben; fehlende
Schritte des Happy Path stehen als Text unter dem jeweiligen Graphen
(„fehlt: Pruefung"). Kommt eine Aktivität in einer Variante mehrfach vor, bleibt die
Darstellung eine lineare Kette und wird nicht zur Schleife.

**Wie das Layout entsteht.** `svgexport.py` rechnet ein Schichtenlayout, wie es
Graphviz' `dot` auch tut: Rückwärtskanten per Tiefensuche finden (im Prozess sind
das die Schleifen), Ränge über den längsten Weg vergeben, Reihenfolge innerhalb
eines Rangs über das Baryzentrum der Nachbarn glätten, dann Koordinaten und
Bézierkurven. Knoten mit Selbstschleife bekommen Kopfraum reserviert, damit der
Bogen nicht durch den Knoten darüber läuft.

## Selbsttests

Zwei Abzählungen laufen bei **jedem** Lauf und brechen bei Abweichung mit
Exitcode 2 ab:

```
Summe aller Kantenhäufigkeiten == Anzahl gültiger Events − Anzahl Cases
Summe der Variantenhäufigkeiten == Anzahl Cases   (jeder Case genau einmal)
```

Ein Case mit *n* Events hat genau *n−1* Übergänge — geht die Rechnung nicht auf,
ist ein Case falsch sortiert oder ein Event verloren gegangen. Bewusst als `raise`,
nicht als `assert`, weil `assert` unter `python -O` entfernt würde.

## Tests

```bash
python -m pytest
```

366 Tests. Datengrundlage der Auswertung ist **ausschließlich**
`tests/testdaten.csv`: eine kleine, handgeschriebene Datei mit bewusst eingebauten
Fehlern und vollständig dokumentiertem Sollergebnis (`tests/testdaten_README.md` —
inklusive der von Hand nachgerechneten Perzentil-Schwellen).

> Tests laufen nie gegen einen großen, echten Datensatz. Ändert sich eine volatile
> Datei, ändert sich das Sollergebnis mit — der Test misst dann nichts mehr und
> eine Test-Lücke bleibt unentdeckt.

Für die generischen Regeln (Spaltenanzahl, Schreibweisen, Trennzeichen, Mapping)
kommen zusätzlich winzige, im Test selbst geschriebene CSV-Schnipsel zum Einsatz.
Die sind ebenso fest und handgeschrieben — sie prüfen die Regel als Regel, nicht
nur das eine Beispiel aus der Referenzdatei.

Die Grafiken werden auf zwei Ebenen geprüft: der **DOT-Quelltext** auf Knoten,
Kanten, Farben und Dicken — und das **SVG** auf wohlgeformtes XML, korrekte
Geometrie (keine überlappenden Knoten, nichts außerhalb der Zeichenfläche) und
die erwarteten Farben. Ein Test stellt zusätzlich sicher, dass das Paket
`graphviz` gar nicht installiert ist, damit die Unabhängigkeit nachweisbar bleibt.

## Projektstruktur

```
├── data/                       # Rohdaten (nicht versioniert)
├── src/
│   ├── mapping.py              # Spalten-Mapping, Presets, Auto-Erkennung
│   ├── ingest.py               # Einlesen & Validierung V01–V08
│   ├── discovery.py            # Directly-Follows-Graph, Varianten, Selbsttests
│   ├── metrics.py              # Case-Dauer, Events je Case, Perzentile
│   ├── anomalies.py            # Rework, Wartezeit-Ausreißer, seltene Pfade
│   ├── visualize.py            # baut die Bilder: Farbregeln, Beschriftungen
│   ├── graphmodel.py           # neutrales Graphmodell (Knoten, Kanten, Cluster)
│   ├── dotexport.py            # Modell -> DOT-Quelltext
│   ├── svgexport.py            # Modell -> SVG, inkl. eigenem Layout
│   ├── main.py                 # Orchestrierung, CLI, Report
│   └── webapp.py               # lokale Weboberfläche (http.server)
├── tests/
│   ├── testdaten.csv           # feste Referenzdatei
│   ├── testdaten_README.md     # Zeilenprotokoll + Sollergebnis
│   └── test_*.py
├── output/                     # generierte Reports (nicht versioniert)
└── requirements.txt
```

## Noch nicht enthalten

- **XES-Direktimport** über pm4py (aktuell nur CSV-Exporte im XES-Spaltenschema)
- Mehrere Logs gleichzeitig vergleichen (aktuell eines nach dem anderen)
