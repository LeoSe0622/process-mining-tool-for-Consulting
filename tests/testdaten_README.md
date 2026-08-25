# testdaten.csv — Referenzdatei mit bekanntem Ergebnis

Diese Datei ist **von Hand erstellt und bewusst fehlerhaft**. Sie ist die einzige
Datengrundlage der Unit-Tests.

> **Warum nur diese Datei?**
> Tests laufen ausschließlich gegen diese kleine, unveränderliche Datei mit
> bekanntem Sollergebnis — niemals gegen einen großen, echten Datensatz (z. B.
> die BPI-Datei). Ein Test gegen eine volatile Datei erkennt keine Test-Lücke:
> ändert sich die Datei, ändert sich das Ergebnis, und der Test misst nichts mehr.
> Wer diese Datei ändert, muss die unten stehenden Sollwerte mit ändern —
> die Tests schlagen sonst fehl, und genau das ist beabsichtigt.

Alle Zahlen unten wurden **von Hand gerechnet** und anschließend gegen die
Programmausgabe gehalten. Sie sind die Referenz, nicht das Protokoll eines Laufs.

## Zeilenprotokoll

Zeile 1 ist die Kopfzeile; die Zeilennummern entsprechen exakt den Nummern in den
Fehlermeldungen des Tools.

| Zeile | Case / Inhalt | Befund | Wirkung |
|---|---|---|---|
| 2–5 | C1: Antrag eingegangen → Pruefung → Genehmigung → Auszahlung | — | vollständiger Durchlauf inkl. Auszahlung |
| 6–10 | C2: Antrag → Pruefung → Nachfrage → Pruefung → Genehmigung | **Rework** | Pruefung kehrt nach der Nachfrage zurück |
| 11 | `C3,Pruefung,2024-01-09T13:00:00` | **V02** | steht in der Datei **vor** dem Startevent (Zeile 12); Zeile bleibt gültig, wird umsortiert |
| 12 | `C3,Antrag eingegangen,2024-01-09T08:30:00` | — | frühestes Event von C3 |
| 13 | `C3,Genehmigung,2024-01-10T09:00:00` | — | Original der Duplikatzeile |
| 14 | `C3,Genehmigung,2024-01-10T09:00:00` | **V04** | exaktes Duplikat von Zeile 13 |
| 15 | `C4,Antrag eingegangen,...` | — | |
| 16 | `C4,Pruefung,nicht-ein-datum` | **V01** | Zeitstempel nicht parsebar → Zeile fällt aus der Analyse |
| 17 | `C4,Genehmigung,2024-01-11T12:00:00` | — | |
| 18 | `,Pruefung,2024-01-11T08:00:00` | **V03** | `case_id` leer → Zeile fällt aus der Analyse |
| 19 | `C4,,2024-01-11T13:00:00` | **V03** | `activity` leer → Zeile fällt aus der Analyse |
| 20 | `C5,Antrag eingegangen,2024-01-12T09:00:00` | **V05** | einziges Event des Case → kein Übergang |
| 21–23 | C6: Antrag → Pruefung → Genehmigung | — | Happy Path |
| 24–26 | C7: Antrag → Pruefung → Genehmigung | — | Happy Path |
| 27–30 | C8: Antrag → **Pruefung → Pruefung** → Genehmigung | **kein Rework** | direkte Wiederholung — zählt bewusst *nicht* als Rücksprung |
| 31–35 | C9: Antrag → Pruefung → Nachfrage → Pruefung → Genehmigung | **Rework** + **Ausreißer** | zweiter Rework-Fall; Pruefung → Genehmigung dauert 2d 20h |
| 36–38 | C10: Antrag → Pruefung → Genehmigung | **Ausreißer** | Antrag → Pruefung dauert 7 Tage statt Stunden |
| 39–41 | C11, Zeilen 39 und 40 mit identischem Zeitstempel | **V08** | Reihenfolge der beiden Events ist nicht durch Daten belegt |
| 42–44 | C12 mit Aktivität `pruefung` (klein) | **V07** | unterscheidet sich von `Pruefung` nur in der Schreibweise |
| 45–47 | C13, Zeile 46 hat ein Feld zu viel | **V06** | 4 Felder statt 3 → Zeile fällt aus der Analyse |
| 48–50 | C14, Zeile 48 hat ein Feld zu wenig | **V06** | 2 Felder statt 3 → Zeile fällt aus der Analyse |

Damit ist jede Regel V01–V08 mindestens einmal abgedeckt, dazu je ein Fall für
Rework, Nicht-Rework und Wartezeit-Ausreißer.

## Sollergebnis im Standardmodus (Duplikate entfernt)

### Mengengerüst

| Größe | Sollwert |
|---|---|
| gelesene Datenzeilen | 49 |
| ungültige Zeilen (V01 + V03 + V06) | 5 (Zeilen 16, 18, 19, 46, 48) |
| Duplikatzeilen (V04) | 1 (Zeile 14) |
| **gültige Events** | **43** |
| **Cases** | **14** (C1–C14) |
| verschiedene Aktivitäten | 6 |
| Prozessvarianten | 8 |

Rechenprobe: 49 = 43 gültige + 5 ungültige + 1 Duplikat.

### Events und Aktivitätsfolge je Case

| Case | Events | Aktivitätsfolge (chronologisch) |
|---|---|---|
| C1 | 4 | Antrag eingegangen → Pruefung → Genehmigung → Auszahlung |
| C2 | 5 | Antrag eingegangen → Pruefung → Nachfrage → Pruefung → Genehmigung |
| C3 | 3 | Antrag eingegangen → Pruefung → Genehmigung |
| C4 | 2 | Antrag eingegangen → Genehmigung |
| C5 | 1 | Antrag eingegangen |
| C6 | 3 | Antrag eingegangen → Pruefung → Genehmigung |
| C7 | 3 | Antrag eingegangen → Pruefung → Genehmigung |
| C8 | 4 | Antrag eingegangen → Pruefung → Pruefung → Genehmigung |
| C9 | 5 | Antrag eingegangen → Pruefung → Nachfrage → Pruefung → Genehmigung |
| C10 | 3 | Antrag eingegangen → Pruefung → Genehmigung |
| C11 | 3 | Antrag eingegangen → Pruefung → Genehmigung |
| C12 | 3 | Antrag eingegangen → **pruefung** → Genehmigung |
| C13 | 2 | Antrag eingegangen → Genehmigung |
| C14 | 2 | Pruefung → Genehmigung |

Summe: 43 Events ✓

C3 zeigt V02 in Aktion: die Datei listet `Pruefung` vor `Antrag eingegangen`,
die Analyse dreht das anhand der Zeitstempel um.

C4, C13 und C14 zeigen die Nebenwirkung ungültiger Zeilen: durch den Ausfall
eines mittleren bzw. ersten Events entstehen die Kanten
`Antrag eingegangen → Genehmigung` und ein Case, der mit `Pruefung` beginnt —
Abläufe, die es real so nicht gab. Genau deshalb werden ungültige Zeilen im
Report ausgewiesen und nicht stillschweigend geschluckt.

### Directly-Follows-Graph — 9 verschiedene Kanten, Summe 29

| Kante | Anzahl | aus Cases |
|---|---|---|
| Pruefung → Genehmigung | 10 | C1, C2, C3, C6, C7, C8, C9, C10, C11, C14 |
| Antrag eingegangen → Pruefung | 9 | C1, C2, C3, C6, C7, C8, C9, C10, C11 |
| Antrag eingegangen → Genehmigung | 2 | C4, C13 |
| Nachfrage → Pruefung | 2 | C2, C9 |
| Pruefung → Nachfrage | 2 | C2, C9 |
| Antrag eingegangen → pruefung | 1 | C12 |
| Genehmigung → Auszahlung | 1 | C1 |
| Pruefung → Pruefung | 1 | C8 |
| pruefung → Genehmigung | 1 | C12 |

Start: Antrag eingegangen (13), Pruefung (1).
Ende: Genehmigung (12), Auszahlung (1), Antrag eingegangen (1).

### Selbsttests

    43 gültige Events − 14 Cases = 29 erwartete Übergänge
    Summe aller Kantenhäufigkeiten im DFG = 29        ✓

    Summe der Variantenhäufigkeiten = 14 = Anzahl Cases   ✓

### Prozessvarianten — 8 Varianten

| # | Fälle | Anteil | Variante |
|---|---|---|---|
| 1 | 5 | 35,7 % | **Antrag eingegangen → Pruefung → Genehmigung** (Happy Path: C3, C6, C7, C10, C11) |
| 2 | 2 | 14,3 % | Antrag eingegangen → Genehmigung (C4, C13) |
| 3 | 2 | 14,3 % | Antrag eingegangen → Pruefung → Nachfrage → Pruefung → Genehmigung (C2, C9) |
| 4 | 1 | 7,1 % | Antrag eingegangen (C5) |
| 5 | 1 | 7,1 % | Antrag eingegangen → Pruefung → Genehmigung → Auszahlung (C1) |
| 6 | 1 | 7,1 % | Antrag eingegangen → Pruefung → Pruefung → Genehmigung (C8) |
| 7 | 1 | 7,1 % | Antrag eingegangen → pruefung → Genehmigung (C12) |
| 8 | 1 | 7,1 % | Pruefung → Genehmigung (C14) |

Die häufigsten 3 Varianten decken 9 von 14 Fällen ab = **64,3 %**.
Sortierung bei Gleichstand: alphabetisch nach der Aktivitätsfolge, damit das
Ergebnis reproduzierbar ist. Der Happy Path ist hier **nicht** strittig (5 > 2).

### Rework

| Aktivität | betroffene Fälle | Rücksprünge |
|---|---|---|
| Pruefung | 2 (C2, C9) | 2 |

Entscheidend ist der Gegentest: **C8 enthält `Pruefung → Pruefung` direkt
hintereinander und taucht bewusst NICHT auf.** Eine direkte Wiederholung ist
kein Rücksprung. Ebenso wenig C3 mit `--keep-duplicates` (dort stünde
`Genehmigung → Genehmigung` direkt hintereinander).

### Wartezeit-Ausreißer (90. Perzentil je Kante, ab 5 Beobachtungen)

Nur zwei Kanten haben genug Beobachtungen, um bewertet zu werden.

**Antrag eingegangen → Pruefung**, n = 9, Werte in Sekunden:

    0 (C11), 3600 (C8), 7200 (C6), 9000 (C1), 10800 (C7),
    14400 (C9), 16200 (C3), 24300 (C2), 604800 (C10)

    Median  = 10800 s = 3h
    Rang    = (9 − 1) · 0,9 = 7,2
    p90     = 24300 + 0,2 · (604800 − 24300) = 140400 s = 1d 15h
    Ausreißer (> p90): C10 mit 604800 s = 7d   (Zeilen 36 → 37)

**Pruefung → Genehmigung**, n = 10, Werte in Sekunden:

    64800 (C8), 72000 (C3), 82800 (C6), 82800 (C7), 82800 (C14),
    90000 (C10), 90000 (C11), 95400 (C1), 154800 (C2), 244800 (C9)

    Median  = (82800 + 90000) / 2 = 86400 s = 1d
    Rang    = (10 − 1) · 0,9 = 8,1
    p90     = 154800 + 0,1 · (244800 − 154800) = 163800 s = 1d 21h 30m
    Ausreißer (> p90): C9 mit 244800 s = 2d 20h   (Zeilen 34 → 35)

**Gesamt: 2 Ausreißer.** Die übrigen sieben Kanten haben 1–2 Beobachtungen und
werden als „n. b." (nicht bewertbar) ausgewiesen, nicht als unauffällig.

### Seltene Pfade

Bei der Standardschwelle von 1 % gilt: **kein Befund.** Das ist kein Fehler,
sondern Arithmetik — die seltenste Kante kommt in 1 von 14 Fällen vor, also in
7,1 % und damit weit über 1 %. Eine Kante kann die 1-%-Schwelle erst ab
**101 Fällen** unterschreiten.

Zum Prüfen der Logik wird die Schwelle im Test angehoben. Bei **10 %** greifen
genau die vier Kanten mit Abdeckung 1/14 = 7,1 %:

| Kante | Fälle | Anteil |
|---|---|---|
| Antrag eingegangen → pruefung | 1 | 7,1 % |
| Genehmigung → Auszahlung | 1 | 7,1 % |
| Pruefung → Pruefung | 1 | 7,1 % |
| pruefung → Genehmigung | 1 | 7,1 % |

Gemessen wird in **Fällen, nicht in Häufigkeiten**.

### Case-Dauern

| Case | Start | Ende | Dauer (s) | lesbar |
|---|---|---|---|---|
| C1 | 08.01. 09:00 | 10.01. 08:15 | 170 100 | 1d 23h 15m |
| C2 | 08.01. 10:00 | 11.01. 10:00 | 259 200 | 3d 0h 0m |
| C3 | 09.01. 08:30 | 10.01. 09:00 | 88 200 | 1d 0h 30m |
| C4 | 10.01. 07:45 | 11.01. 12:00 | 101 700 | 1d 4h 15m |
| C5 | 12.01. 09:00 | 12.01. 09:00 | 0 | 0m |
| C6 | 15.01. 08:00 | 16.01. 09:00 | 90 000 | 1d 1h 0m |
| C7 | 16.01. 08:00 | 17.01. 10:00 | 93 600 | 1d 2h 0m |
| C8 | 17.01. 08:00 | 18.01. 09:00 | 90 000 | 1d 1h 0m |
| C9 | 18.01. 08:00 | 22.01. 10:00 | 352 800 | 4d 2h 0m |
| C10 | 19.01. 08:00 | 27.01. 09:00 | 694 800 | 8d 1h 0m |
| C11 | 22.01. 08:00 | 23.01. 09:00 | 90 000 | 1d 1h 0m |
| C12 | 23.01. 08:00 | 24.01. 09:00 | 90 000 | 1d 1h 0m |
| C13 | 24.01. 08:00 | 25.01. 09:00 | 90 000 | 1d 1h 0m |
| C14 | 25.01. 10:00 | 26.01. 09:00 | 82 800 | 23h 0m |

Summe der Dauern = 2 293 200 s.

| Verteilung | Dauer (s) | Events je Case |
|---|---|---|
| Min | 0 | 1 |
| Max | 694 800 | 5 |
| Median | 90 000 | 3 |
| Durchschnitt | 163 800 | 43/14 ≈ 3,07 |

### Validierungsbefunde

| Regel | Anzahl | Fundstellen |
|---|---|---|
| V01 | 1 | Zeile 16 |
| V02 | 1 | Case C3 |
| V03 | 2 | Zeilen 18, 19 |
| V04 | 1 | Zeile 14 |
| V05 | 1 | Case C5 |
| V06 | 2 | Zeilen 46 (ein Feld zu viel), 48 (ein Feld zu wenig) |
| V07 | 1 | `Pruefung` (13x) vs. `pruefung` (1x) |
| V08 | 1 | Case C11, Zeilen 39 und 40 |
| **gesamt** | **10** | |

## Sollergebnis mit `--keep-duplicates`

Die Duplikatzeile 14 bleibt als eigenständiges Event erhalten:

| Größe | Sollwert |
|---|---|
| gültige Events | 44 |
| Cases | 14 |
| C3 Events / Folge | 4 · Antrag eingegangen → Pruefung → Genehmigung → Genehmigung |
| zusätzliche Kante | Genehmigung → Genehmigung (1) |
| Summe DFG-Kanten | 30 |
| DFG-Selbsttest | 44 − 14 = 30 ✓ |
| Varianten | 9 (C3 bildet eine eigene Variante, Happy Path sinkt auf 4 Fälle) |
| V08 zusätzlich | Case C3 (Zeilen 13 und 14 tragen denselben Zeitstempel) |
| Rework | unverändert: `Genehmigung → Genehmigung` steht direkt hintereinander |

Die Case-Dauern ändern sich nicht — das Duplikat trägt keinen neuen Zeitpunkt bei.

## Sollergebnis des visuellen Reports (Phase 3)

Geprüft wird auf zwei Ebenen: der **DOT-Quelltext** (Knoten, Kanten, Farben,
Dicken) und das **SVG** (wohlgeformtes XML, Geometrie, Farben). Beides erzeugt
das Tool selbst — Graphviz wird nicht benötigt.

### Gesamtmedian aller Wartezeiten — Bezugsgröße der Ampel

Alle 29 Wartezeiten des Logs, sortiert (in Sekunden):

    0, 3.600, 7.200, 9.000, 10.800, 10.800, 14.400, 16.200, 18.000, 20.400,
    21.600, 24.300, 59.700, 64.800, [65.700], 72.000, 75.600, 79.200, 82.800,
    82.800, 82.800, 90.000, 90.000, 90.000, 95.400, 101.700, 154.800, 244.800,
    604.800

n = 29 (ungerade), der Median ist der **15. Wert = 65.700 s = 18h 15m**.

### Kantenfarben der Prozesslandkarte

| Kante | n | Ø-Wartezeit | Ampel | Grund |
|---|---|---|---|---|
| Pruefung → Genehmigung | 10 | 1d 5h 27m | **rot** | Ausreißer C9 (2d 20h) |
| Antrag eingegangen → Pruefung | 9 | 21h 18m 20s | **rot** | Ausreißer C10 (7d) |
| Antrag eingegangen → Genehmigung | 2 | 1d 2h 37m 30s | grau | n < 5 |
| Nachfrage → Pruefung | 2 | 5h 20m | grau | n < 5 |
| Pruefung → Nachfrage | 2 | 18h 47m 30s | grau | n < 5 |
| Antrag eingegangen → pruefung | 1 | 3h 0m | grau | n < 5 |
| Genehmigung → Auszahlung | 1 | 18h 15m | grau | n < 5 |
| Pruefung → Pruefung | 1 | 6h 0m | grau | n < 5 |
| pruefung → Genehmigung | 1 | 22h 0m | grau | n < 5 |

**2 rote, 7 graue Kanten — keine grüne, keine gelbe.** Das ist kein Fehler: nur
zwei Kanten haben genug Beobachtungen, um bewertet zu werden, und beide enthalten
einen Ausreißer. Grün und Gelb werden deshalb mit synthetischen Fällen im Test
geprüft (sechs schnelle A→B gegen sechs langsame C→D, Gesamtmedian 50.030 s).

### Kantendicken (penwidth, proportional zur häufigsten Kante)

| Anzahl | Rechnung | penwidth |
|---|---|---|
| 10 | 1 + 5 · 10/10 | 6,0 |
| 9 | 1 + 5 · 9/10 | 5,5 |
| 2 | 1 + 5 · 2/10 | 2,0 |
| 1 | 1 + 5 · 1/10 | 1,5 |

### Knotenmarkierung

| Aktivität | Markierung |
|---|---|
| Antrag eingegangen | hellblau gefüllt **und** doppelter Rand (Start: 13, Ende: 1 — Case C5) |
| Pruefung | hellblau gefüllt (Start: 1 — Case C14) |
| Genehmigung | doppelter Rand (Ende: 12) |
| Auszahlung | doppelter Rand (Ende: 1) |
| Nachfrage, pruefung | ohne Markierung |

`Pruefung` und `pruefung` bleiben **zwei getrennte Knoten** — so wird der
V07-Befund im Bild sichtbar.

### Variantenvergleich — 4 Cluster

| Cluster | Variante | Zusatzschritt (orange) | fehlt |
|---|---|---|---|
| 0 | **HAPPY PATH** — 5 Fälle (35,7 %): Antrag eingegangen → Pruefung → Genehmigung | — | — |
| 1 | Abweichung 1 — 2 Fälle (14,3 %): Antrag eingegangen → Genehmigung | — | Pruefung |
| 2 | Abweichung 2 — 2 Fälle (14,3 %): Antrag → Pruefung → Nachfrage → Pruefung → Genehmigung | **Nachfrage** | — |
| 3 | Abweichung 3 — 1 Fall (7,1 %): Antrag eingegangen | — | Pruefung, Genehmigung |

Genau **ein** Knoten im ganzen Bild ist orange (`Nachfrage` in Cluster 2).

Cluster 2 enthält `Pruefung` zweimal. Die Knoten-IDs sind positionsbezogen
(`v2_1` und `v2_3`), damit daraus eine lineare Kette wird und keine Schleife.

### Layout der Prozesslandkarte (SVG)

Das Schichtenlayout muss die Aktivitäten in dieser Rangfolge anordnen:

| Rang | Aktivitäten |
|---|---|
| 0 | Antrag eingegangen |
| 1 | pruefung, Pruefung |
| 2 | Genehmigung, Nachfrage |
| 3 | Auszahlung |

`Nachfrage → Pruefung` ist die einzige Rückwärtskante (sie schließt mit
`Pruefung → Nachfrage` einen Kreis) und wird unten herum geführt.
`Pruefung → Pruefung` ist eine Selbstschleife und wird als Bogen über dem Knoten
gezeichnet; dafür reserviert das Layout Kopfraum, sonst liefe der Bogen durch den
darüberliegenden Knoten `pruefung`.

Zugesichert wird außerdem: **keine zwei Knotenkästen überlappen sich**, und kein
gezeichnetes Element liegt außerhalb der Zeichenfläche.
