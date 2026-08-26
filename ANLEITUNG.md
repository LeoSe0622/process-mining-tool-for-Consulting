# Anleitung — Process-Mining-Tool

Schritt-für-Schritt-Bedienung. Das `README.md` daneben ist die Nachschlage-Referenz;
dieses Dokument ist der Weg vom leeren Terminal zum fertigen Report.

---

## 0. Erst prüfen: Sind Sie im richtigen Prompt?

Alle Befehle in dieser Anleitung gehören in **PowerShell**, nicht in den
Python-Interpreter. Der Unterschied steht am Zeilenanfang:

| Prompt | Wo Sie sind | Was dort hingehört |
|---|---|---|
| `PS C:\...>` | **PowerShell** — hier richtig | die Befehle aus dieser Anleitung |
| `>>>` | Python-Interpreter | Python-Code |

Wenn Sie `>>>` sehen, tippen Sie **`exit()`** und Enter (oder **Strg+Z**, dann
Enter). Danach sind Sie zurück in PowerShell.

> **Wie man dort hineinrutscht:** `python` ohne weitere Angaben startet den
> Interpreter. Alles Weitere landet dann als Python-Code darin und scheitert mit
> `SyntaxError` oder `IndentationError`. Immer die *ganze* Befehlszeile eingeben,
> nie nur `python`.

---

## 1. Einmalig einrichten

> **Auf diesem Rechner bereits erledigt.** Der Ordner `.venv` existiert und
> `pytest` ist installiert — Sie können direkt zu Abschnitt 2 springen. Dieser
> Abschnitt gilt für eine frische Kopie des Projekts auf einem anderen Rechner.

Terminal im Projektordner öffnen:

```
C:\Users\Leona\Documents\Spezialisierungsprojekte\process-mining-tool-for-Consulting
```

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Das war's. Installiert wird dabei **nur `pytest`** für die Tests — das Tool selbst
braucht keine Fremdpakete. Kein Graphviz, nichts systemweit.

> **Wichtig:** Alle Befehle unten werden **aus dem Projektordner heraus** ausgeführt.
> Wenn Sie woanders stehen, findet Python das Modul `src` nicht.

---

## 2. Zwei Wege — welchen nehmen?

Es gibt zwei Einstiegspunkte, die **dieselbe** Analyse ausführen und dieselben
Dateien in `output\` schreiben:

| | Befehl | Wann |
|---|---|---|
| **Weboberfläche** | `python -m src.webapp` | Normalfall: ansehen, durchklicken, herunterladen |
| **Kommandozeile** | `python -m src.main …` | Automatisierung, Skripte, alle Feineinstellungen |

Wenn Sie unsicher sind: nehmen Sie die Weboberfläche.

---

## 2a. Weboberfläche (empfohlen)

```powershell
.venv\Scripts\python.exe -m src.webapp
```

Der Browser öffnet sich automatisch. Im Terminal steht:

```
Process-Mining-Tool — lokale Weboberfläche
  Adresse      : http://127.0.0.1:8420/
  Ergebnisse   : ...\output
  Beenden      : Strg+C
```

**So bedienen Sie sie — zwei Wege:**

**A) Datei hineinziehen (am bequemsten)**

1. Die CSV aus dem Explorer — aus **irgendeinem** Ordner — auf die gestrichelte
   Fläche **„Datei hierher ziehen"** ziehen und loslassen.
   Alternativ auf die Fläche klicken und die Datei im Dialog auswählen.
2. Die Analyse startet sofort, die Ergebnisseite erscheint von selbst.

Erlaubt sind `.csv`, `.log`, `.tsv`, `.txt` bis 64 MB. Ihre Originaldatei wird
nicht verändert und nicht verschoben — der Server legt nur für die Dauer der
Sitzung eine Arbeitskopie an und räumt sie beim Beenden weg.

**B) Pfad eintippen**

1. Im Textfeld steht bereits die Beispieldatei — für den ersten Versuch einfach
   auf **Analysieren** klicken.
2. Für ein eigenes Log den Pfad eintippen, z. B. `data\mein_log.csv`.
   Relative Pfade zählen ab dem Projektordner.

Dieser Weg funktioniert auch ohne JavaScript und hat keine Größenbegrenzung —
für sehr große Logs ist er der richtige.

**In beiden Fällen** zeigt die Ergebnisseite alles auf einmal: Kennzahlen, beide
Prozessbilder, alle Tabellen und Download-Links für jede erzeugte Datei. Über
**„← Neue Datei analysieren"** geht es zurück; der Server läuft weiter, Sie können
beliebig viele Logs nacheinander auswerten.

**Beenden:** im Terminalfenster **Strg+C** drücken. Solange der Server läuft, ist
das Fenster belegt.

Nützliche Zusätze:

```powershell
.venv\Scripts\python.exe -m src.webapp --port 9000     # anderer Port
.venv\Scripts\python.exe -m src.webapp --no-browser    # Browser nicht öffnen
```

> **„Port 8420 ist bereits belegt"** heißt fast immer: der Server läuft schon in
> einem anderen Fenster. Entweder dort weiterarbeiten oder mit `--port 8421`
> einen zweiten starten.

Der Server ist nur über `127.0.0.1` erreichbar — es verlässt nichts Ihren Rechner,
und niemand im Netzwerk kann darauf zugreifen.

---

## 2b. Kommandozeile

```powershell
.venv\Scripts\python.exe -m src.main
```

Ohne weitere Angaben nimmt das Tool die mitgelieferte Beispieldatei
`tests\testdaten.csv` und schreibt alles nach `output\`. Der Report erscheint
zusätzlich im Terminal.

**Warum `.venv\Scripts\python.exe` und nicht `python`?** So funktioniert es
garantiert, ohne das venv vorher zu aktivieren. Wenn Sie lieber aktivieren:

```powershell
.venv\Scripts\Activate.ps1     # danach genügt: python -m src.main
```

Sollte PowerShell das mit einer Meldung zur Ausführungsrichtlinie ablehnen,
bleiben Sie einfach beim direkten Aufruf oben — der umgeht das Problem.

---

## 3. Ein eigenes Event-Log analysieren

### 3.1 Wohin mit der Datei

Wenn Sie die Weboberfläche nutzen: **nirgendwohin.** Ziehen Sie die Datei direkt
aus ihrem Ordner auf die Ablagefläche — sie darf liegenbleiben, wo sie liegt.

Für die Kommandozeile (oder wenn Sie das Log dauerhaft im Projekt haben wollen)
legen Sie Ihre CSV in den Ordner `data\`. Der ist dafür da und wird **nicht** mit
ins Git-Repository übernommen — echte Prozessdaten bleiben lokal.

```
data\mein_log.csv
```

### 3.2 Was in der Datei stehen muss

Das Tool braucht genau drei Informationen pro Zeile:

| Rolle | Bedeutung | Beispiel |
|---|---|---|
| `case_id` | Welcher Vorgang? | `A-4711` |
| `activity` | Welcher Prozessschritt? | `Rechnung geprüft` |
| `timestamp` | Wann? | `2024-01-08T09:00:00` |

**Wie die Spalten heißen, ist egal.** Das Tool erkennt gängige Namen selbst —
`Fallnummer`, `Vorgangsnummer`, `Aktivität`, `Schritt`, `Zeitstempel`, `Datum`,
ebenso die XES-Felder `case:concept:name` / `concept:name` / `time:timestamp`.

Ebenfalls automatisch erkannt:

- **Trennzeichen** — Komma, Semikolon, Tabulator oder Pipe. Ein Excel-Export mit
  Semikolon läuft ohne Zutun.
- **Kodierung** — UTF-8, sonst cp1252 (also auch ältere Excel-Exporte mit Umlauten).
- **Datumsformat** — `2024-01-08T09:00:00`, `2024-01-08 09:00`, `08.01.2024 09:00`,
  auch mit Zeitzone (`+01:00` oder `Z`).

Ein gültiges Log kann also schlicht so aussehen:

```csv
Fallnummer;Aktivität;Zeitstempel
1;Antrag eingegangen;01.03.2024 08:00
1;Prüfung;01.03.2024 10:30
1;Freigabe;02.03.2024 09:00
2;Antrag eingegangen;01.03.2024 09:00
2;Freigabe;03.03.2024 09:00
```

### 3.3 Starten

In der Weboberfläche: Pfad ins Textfeld, **Analysieren**. Auf der Kommandozeile:

```powershell
.venv\Scripts\python.exe -m src.main data\mein_log.csv
```

Im Kopf des Reports steht, was erkannt wurde — kontrollieren Sie diese Zeilen:

```
Spalten-Mapping : case_id <- 'Fallnummer', activity <- 'Aktivität', timestamp <- 'Zeitstempel'
Trennzeichen    : ';' | Kodierung: utf-8-sig
```

Stimmt das nicht, geben Sie es von Hand vor (siehe Abschnitt 6).

---

## 4. Was dabei herauskommt

Alles landet in `output\`. Elf Dateien:

| Datei | Wofür |
|---|---|
| **`report.txt`** | Der Gesamtbericht zum Lesen — hier fangen Sie an |
| **`prozesslandkarte.svg`** | Das Prozessbild — Doppelklick öffnet es im Browser |
| **`varianten_vergleich.svg`** | Happy Path neben den drei häufigsten Abweichungen |
| `transitions.csv` | Kantenliste des Prozessgraphen |
| `cases.csv` | Je Fall: Eventanzahl, Start, Ende, Dauer |
| `variants.csv` | Je Variante: Fallzahl, Anteil, Ablauf |
| `rework.csv` | Aktivitäten mit Rücksprüngen |
| `waiting_times.csv` | Je Übergang: Verteilung der Wartezeiten |
| `waiting_time_outliers.csv` | Jeder Ausreißer mit Fall und Quellzeile |
| `rare_paths.csv` | Seltene Pfade |
| `validation_issues.csv` | Jeder Datenfehler mit Regel und Zeilennummer |
| `*.dot` | Bildquellen im Graphviz-Format (nur relevant, wenn Sie Graphviz nutzen) |

Die CSVs sind zum Weiterarbeiten in Excel gedacht, `report.txt` zum Lesen.

### Den Report lesen

Elf Abschnitte, in dieser Reihenfolge:

1. **Mengengerüst** — wie viele Zeilen gelesen, wie viele davon brauchbar
2. **Selbsttest** — Beweis, dass kein Event verlorenging (muss `BESTANDEN` sein)
3. **Top-Übergänge** — die häufigsten Schrittfolgen
4. **Start-/Endaktivitäten** — womit Vorgänge anfangen und aufhören
5. **Verteilung** — Dauer und Eventanzahl je Fall (Min/Max/Median/⌀)
6. **Prozessvarianten** — der Happy Path und wie stark der Prozess zerfasert
7. **Rework** — wo Vorgänge zurückspringen
8. **Wartezeit-Ausreißer** — wo einzelne Fälle liegenbleiben
9. **Seltene Pfade** — Abweichungen vom Standardprozess
10. **Cases im Detail** — Tabelle aller Vorgänge, längster zuerst
11. **Validierungsbefunde** — jeder Datenfehler mit Zeilennummer

**Schauen Sie immer auf Abschnitt 11.** Ungültige Zeilen werden nie stillschweigend
verworfen, aber sie verändern das Bild: fällt ein Event in der Mitte aus, entsteht
im Graphen eine Kante zwischen zwei Schritten, die real nie aufeinanderfolgten.

### Die Bilder ansehen

Doppelklick auf `output\prozesslandkarte.svg` im Explorer — sie öffnet sich im
Browser. Aus dem Terminal heraus:

```powershell
Invoke-Item output\prozesslandkarte.svg
```

SVG ist verlustfrei skalierbar und lässt sich direkt in PowerPoint einfügen.
Brauchen Sie ein Pixelbild: im Browser öffnen, Rechtsklick → Bild speichern.

**Die Ampelfarben der Kanten:**

| Farbe | Bedeutung |
|---|---|
| 🟩 grün | schneller als der Median aller Wartezeiten |
| 🟨 gelb | langsamer als der Median, aber ohne Ausreißer |
| 🟥 rot | enthält mindestens einen Wartezeit-Ausreißer |
| ⬜ grau | zu wenige Beobachtungen — **nicht bewertbar**, nicht "unauffällig" |

Die Kantendicke zeigt die Häufigkeit. Hellblau gefüllte Knoten sind
Startaktivitäten, ein doppelter Rand markiert Endaktivitäten. Eine Legende steht
im Bild.

---

## 5. Die wichtigsten Varianten des Aufrufs

```powershell
# Standardlauf
.venv\Scripts\python.exe -m src.main data\mein_log.csv

# Report nicht im Terminal ausgeben, nur Dateien schreiben
.venv\Scripts\python.exe -m src.main data\mein_log.csv -q

# Ergebnisse woanders ablegen
.venv\Scripts\python.exe -m src.main data\mein_log.csv -o C:\Auswertung\Kunde_A

# Ohne Bilder (schneller, wenn Sie nur die Zahlen brauchen)
.venv\Scripts\python.exe -m src.main data\mein_log.csv --no-graphics

# Mehr Zeilen in den Ranglisten
.venv\Scripts\python.exe -m src.main data\mein_log.csv --top 25
```

---

## 6. Wenn die Automatik danebenliegt

### Spalten von Hand zuordnen

```powershell
.venv\Scripts\python.exe -m src.main data\export.csv `
  --map case_id="Auftrag Nr" `
  --map activity="Bearbeitungsschritt" `
  --map timestamp="Buchungszeit"
```

(Das Zeichen `` ` `` am Zeilenende ist die PowerShell-Zeilenfortsetzung. Sie können
alles auch in eine Zeile schreiben.)

Für Exporte im XES-Schema genügt:

```powershell
.venv\Scripts\python.exe -m src.main data\export.csv --mapping-preset xes
```

### Trennzeichen oder Kodierung erzwingen

```powershell
.venv\Scripts\python.exe -m src.main data\export.csv --delimiter ";" --encoding cp1252
```

---

## 7. Stellschrauben der Analyse

Diese Werte haben sinnvolle Voreinstellungen. Ändern Sie sie nur bewusst.

| Option | Default | Wirkung |
|---|---|---|
| `--percentile 90` | 90 | Ab welchem Perzentil eine Wartezeit als Ausreißer gilt |
| `--min-observations 5` | 5 | Ab wie vielen Beobachtungen eine Kante überhaupt bewertet wird |
| `--rare-threshold 0.01` | 1 % | Unter welchem Fallanteil ein Pfad als „selten" gilt |
| `--keep-duplicates` | aus | Exakte Duplikatzeilen behalten statt entfernen |
| `--variant-graphs 3` | 3 | Wie viele Abweichungen neben dem Happy Path gezeigt werden |

**Zu `--min-observations`:** Eine Kante mit drei Beobachtungen hat als 90. Perzentil
praktisch ihr Maximum — man würde per Konstruktion immer einen „Ausreißer" finden.
Deshalb bleiben solche Kanten grau und unbewertet. Setzen Sie den Wert nur herunter,
wenn Sie wissen, dass Sie damit Rauschen erzeugen.

**Zu `--rare-threshold`:** Bei weniger als 101 Fällen kann rechnerisch keine Kante
unter 1 % liegen — der Report weist das dann ausdrücklich aus. Bei kleinen Logs
lohnt ein höherer Wert, etwa `--rare-threshold 0.1`.

---

## 8. Wenn etwas nicht klappt

Das Tool meldet Probleme im Klartext und sagt dazu, was zu tun ist.

| Meldung | Ursache | Lösung |
|---|---|---|
| `FEHLER beim Einlesen: Event-Log nicht gefunden` | Pfad stimmt nicht | Dateinamen prüfen, aus dem Projektordner starten |
| `Keine Spalte für die Rolle 'case_id' gefunden` | Spaltennamen unbekannt | Mit `--map` zuordnen (Abschnitt 6) |
| `Mehrdeutig: für die Rolle ... passen mehrere Spalten` | Zwei plausible Kandidaten | Mit `--map` entscheiden — das Tool rät bewusst nicht |
| `Pflichtspalten fehlen` | `--map` zeigt auf eine Spalte, die es nicht gibt | Schreibweise in der Kopfzeile vergleichen |
| `... weder als utf-8-sig noch als cp1252 lesbar` | Exotische Kodierung | `--encoding` mit dem richtigen Wert setzen |
| `FEHLER im Selbsttest` | Interner Fehler in der Berechnung | Sollte nie auftreten — bitte melden, die Meldung nennt die Differenz |
| `Port 8420 ist bereits belegt` | Server läuft schon in einem anderen Fenster | Dort weiterarbeiten oder `--port 8421` |
| `Dieser Dateityp wird nicht unterstützt` | Hineingezogene Datei hat eine andere Endung | Nur `.csv`, `.log`, `.tsv`, `.txt` — sonst über das Pfadfeld |
| `Die Datei ist zu groß` | Hineingezogene Datei über 64 MB | Über das Pfadfeld analysieren, das hat keine Grenze |

In der **Weboberfläche** erscheinen dieselben Fehler als verständlicher Kasten auf
der Seite — nie als Python-Traceback im Browser. Das Eingabefeld bleibt daneben
stehen, Sie können den Pfad also direkt korrigieren.

**Exitcodes** (für Skripte): `0` Erfolg · `1` Log unbrauchbar · `2` Selbsttest
fehlgeschlagen · `3` Konfigurationsfehler.

**Alle Optionen auf einen Blick:**

```powershell
.venv\Scripts\python.exe -m src.main --help
```

---

## 9. Tests laufen lassen

Nach jeder Änderung am Code sinnvoll:

```powershell
.venv\Scripts\python.exe -m pytest
```

Erwartet: `366 passed`. Die Tests laufen ausschließlich gegen die feste
Referenzdatei `tests\testdaten.csv`, deren Sollergebnis in
`tests\testdaten_README.md` von Hand nachgerechnet dokumentiert ist — nie gegen
ein echtes, sich änderndes Log.

---

## 10. Kurzreferenz

```powershell
# Einrichten (einmalig)
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# Weboberfläche — der bequeme Weg (Beenden: Strg+C)
.venv\Scripts\python.exe -m src.webapp

# Kommandozeile
.venv\Scripts\python.exe -m src.main data\mein_log.csv

# Ergebnis ansehen
notepad output\report.txt
Invoke-Item output\prozesslandkarte.svg      # kurz: ii output\prozesslandkarte.svg
Invoke-Item output\varianten_vergleich.svg

# Testen
.venv\Scripts\python.exe -m pytest
```
