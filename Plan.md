Projektstruktur
process-mining-tool/
├── data/               # Rohdaten (Event-Logs, CSV/XES)
├── src/
│   ├── ingest.py       # Einlesen & Validierung
│   ├── discovery.py    # Directly-Follows-Graph, Varianten
│   ├── metrics.py       # Case-Dauer, Wartezeiten
│   ├── anomalies.py     # Schleifen, Ausreißer
│   ├── report.py        # Visualisierung (graphviz)
│   └── main.py          # Orchestrierung
├── tests/
│   └── testdaten.csv    # feste, kleine Test-Datei — NICHT gegen die BPI-Datei testen
└── output/               # generierte Reports

Der Punkt mit der festen testdaten.csv ist kein Zufall — das ist exakt die Lehre aus deinem ersten Controlling-Review: Tests laufen gegen eine kleine, handgeschriebene Datei mit bekanntem Ergebnis, niemals gegen die große, volatile BPI-Datei.

Phase 1 — Grundgerüst

Datenmodell: Event(case_id, activity, timestamp). Ein Case ist eine nach Zeitstempel sortierte Liste von Events.

ingest.py — Validierungsregeln:

V01: Zeitstempel muss parsebar sein
V02: Nach Sortierung müssen Zeitstempel innerhalb eines Falls chronologisch sein (nicht voraussetzen — prüfen)
V03: case_id und activity dürfen nicht leer sein
V04: exakte Duplikatzeilen markieren
V05: Fälle mit nur einem Event separat auszählen (kein echter "Prozess")

discovery.py — Directly-Follows-Graph:
Pro Case die Aktivitätsfolge bilden, für jedes aufeinanderfolgende Paar (A, B) einen Zähler erhöhen: DFG[(A,B)] += 1. Ergebnis: eine Kantenliste mit Häufigkeiten — das ist dein automatisch erzeugtes Prozessdiagramm.

Eingebauter Selbsttest (dein "Abstimmbrücke"-Äquivalent): Summe aller Kantenhäufigkeiten im DFG muss exakt Gesamtzahl Events − Anzahl Fälle ergeben, weil ein Fall mit n Events genau n−1 Übergänge hat. Rechnet die Summe nicht auf, ist ein Fall falsch sortiert oder ein Event verloren gegangen — ein mathematischer Beweis für Vollständigkeit, kein Bauchgefühl.

metrics.py: Case-Dauer (letzter − erster Zeitstempel), Anzahl Events pro Fall, daraus Min/Max/Median/Durchschnitt über alle Fälle.

Output Phase 1: einfacher Text-/CSV-Report — Top-10-Übergänge, Case-Dauer-Verteilung, Gesamtzahlen.

Phase 2 — Generalisierung
Generisches Einlesen: Spalten-Mapping statt fixer Namen ({"case_id": "Case ID", "activity": "concept:name", ...}), orientiert an den XES-Standardfeldern. XES selbst später optional über pm4py's Reader zusätzlich zu CSV.
Variantenerkennung: pro Case die komplette Sequenz als Tupel bilden, identische Sequenzen gruppieren und zählen. Häufigste Sequenz = Happy Path.
Anomalie-Erkennung, zwei konkrete Regeln:
Rework: dieselbe Aktivität taucht im selben Fall mehrfach nicht-direkt-aufeinanderfolgend auf → Rework-Zähler pro Aktivität
Wartezeit-Ausreißer: für jede Kante die Verteilung der Zeitdifferenzen berechnen, Ausreißer = alles über dem 90.-Perzentil (statt nur Durchschnitt, weil ein einzelner Extremfall sonst den Durchschnitt verzerrt)
Seltene Pfade: Kanten, die in unter 1 % der Fälle vorkommen, als Abweichung vom Standardprozess markieren

Phase 3 — Visueller Report
Prozesslandkarte mit graphviz: Knoten = Aktivitäten, Kantendicke proportional zur Häufigkeit, Kantenbeschriftung mit Anzahl + Ø-Wartezeit
Ampel-Farbcodierung pro Kante: grün (< Median), gelb (Median bis 90. Perzentil), rot (> 90. Perzentil) — genau die Logik, die du schon aus deinem Excel-Report kennst
Variantenvergleich: Happy Path als Hauptgraph, die drei häufigsten Abweichungen daneben, mit Angabe welche Schritte zusätzlich oder fehlend sind

Phase 4 - Optimierung der Nutzung
Das Programm soll nach dieser Phase nahe zu Produktion ready sein und damit die nutzung angenehm mit einer kleinen UX entweder im Terminal oder irrgendwie anders mit einer https Seite. egal wie für den report soll man nichts manuell öffnen müssen und der input soll auch nicht zwangsläufig über --input erfolgen.