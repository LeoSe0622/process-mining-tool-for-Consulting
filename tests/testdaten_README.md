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

## Zeilenprotokoll

Zeile 1 ist die Kopfzeile; die Zeilennummern entsprechen exakt den Nummern in den
Fehlermeldungen des Tools.

| Zeile | Inhalt | Befund | Wirkung |
|---|---|---|---|
| 2–5 | C1: Antrag eingegangen → Pruefung → Genehmigung → Auszahlung | — | 4 gültige Events, vollständiger Happy Path |
| 6–10 | C2: Antrag eingegangen → Pruefung → Nachfrage → Pruefung → Genehmigung | — | 5 gültige Events, enthält eine Rework-Schleife |
| 11 | `C3,Pruefung,2024-01-09T13:00:00` | **V02** | steht in der Datei **vor** dem Startevent des Case (Zeile 12); Zeile bleibt gültig, wird durch Sortierung an die richtige Position gebracht |
| 12 | `C3,Antrag eingegangen,2024-01-09T08:30:00` | — | frühestes Event von C3 |
| 13 | `C3,Genehmigung,2024-01-10T09:00:00` | — | Original der Duplikatzeile |
| 14 | `C3,Genehmigung,2024-01-10T09:00:00` | **V04** | exaktes Duplikat von Zeile 13 |
| 15 | `C4,Antrag eingegangen,2024-01-10T07:45:00` | — | |
| 16 | `C4,Pruefung,nicht-ein-datum` | **V01** | Zeitstempel nicht parsebar → Zeile fällt aus der Analyse |
| 17 | `C4,Genehmigung,2024-01-11T12:00:00` | — | |
| 18 | `,Pruefung,2024-01-11T08:00:00` | **V03** | `case_id` leer → Zeile fällt aus der Analyse |
| 19 | `C4,,2024-01-11T13:00:00` | **V03** | `activity` leer → Zeile fällt aus der Analyse |
| 20 | `C5,Antrag eingegangen,2024-01-12T09:00:00` | **V05** | einziges Event des Case → C5 liefert keinen Übergang |

Damit ist jede Regel V01–V05 mindestens einmal abgedeckt.

## Sollergebnis im Standardmodus (Duplikate entfernt)

### Mengengerüst

| Größe | Sollwert |
|---|---|
| gelesene Datenzeilen | 19 |
| ungültige Zeilen (V01 + V03) | 3 (Zeilen 16, 18, 19) |
| Duplikatzeilen (V04) | 1 (Zeile 14) |
| **gültige Events** | **15** |
| **Cases** | **5** (C1, C2, C3, C4, C5) |

Rechenprobe: 19 = 15 gültige + 3 ungültige + 1 Duplikat.

### Events je Case

| Case | Events | Aktivitätsfolge (chronologisch) |
|---|---|---|
| C1 | 4 | Antrag eingegangen → Pruefung → Genehmigung → Auszahlung |
| C2 | 5 | Antrag eingegangen → Pruefung → Nachfrage → Pruefung → Genehmigung |
| C3 | 3 | Antrag eingegangen → Pruefung → Genehmigung |
| C4 | 2 | Antrag eingegangen → Genehmigung |
| C5 | 1 | Antrag eingegangen |

C3 zeigt V02 in Aktion: die Datei listet `Pruefung` vor `Antrag eingegangen`,
die Analyse dreht das anhand der Zeitstempel um.

C4 zeigt eine wichtige Nebenwirkung: weil das mittlere Event (Zeile 16) wegen
V01 ausfällt, entsteht die Kante `Antrag eingegangen → Genehmigung`, die es im
realen Prozess so nicht gab. Deshalb werden ungültige Zeilen im Report
ausgewiesen und nicht stillschweigend geschluckt.

### Directly-Follows-Graph — 6 verschiedene Kanten, Summe 10

| Kante | Anzahl | aus Cases |
|---|---|---|
| Antrag eingegangen → Pruefung | 3 | C1, C2, C3 |
| Pruefung → Genehmigung | 3 | C1, C2, C3 |
| Antrag eingegangen → Genehmigung | 1 | C4 |
| Genehmigung → Auszahlung | 1 | C1 |
| Nachfrage → Pruefung | 1 | C2 |
| Pruefung → Nachfrage | 1 | C2 |

### Selbsttest

    15 gültige Events − 5 Cases = 10 erwartete Übergänge
    Summe aller Kantenhäufigkeiten im DFG = 10   ✓

### Case-Dauern

| Case | Start | Ende | Dauer (s) | Dauer lesbar |
|---|---|---|---|---|
| C1 | 2024-01-08 09:00 | 2024-01-10 08:15 | 170 100 | 1d 23h 15m |
| C2 | 2024-01-08 10:00 | 2024-01-11 10:00 | 259 200 | 3d 0h 0m |
| C3 | 2024-01-09 08:30 | 2024-01-10 09:00 | 88 200 | 1d 0h 30m |
| C4 | 2024-01-10 07:45 | 2024-01-11 12:00 | 101 700 | 1d 4h 15m |
| C5 | 2024-01-12 09:00 | 2024-01-12 09:00 | 0 | 0m |

| Verteilung | Dauer (s) | Events je Case |
|---|---|---|
| Min | 0 | 1 |
| Max | 259 200 | 5 |
| Median | 101 700 | 3 |
| Durchschnitt | 123 840 | 3,0 |

### Validierungsbefunde

| Regel | Anzahl | Fundstellen |
|---|---|---|
| V01 | 1 | Zeile 16 |
| V02 | 1 | Case C3 |
| V03 | 2 | Zeilen 18, 19 |
| V04 | 1 | Zeile 14 |
| V05 | 1 | Case C5 |
| **gesamt** | **6** | |

## Sollergebnis mit `--keep-duplicates`

Die Duplikatzeile 14 bleibt als eigenständiges Event erhalten:

| Größe | Sollwert |
|---|---|
| gültige Events | 16 |
| Cases | 5 |
| C3 Events / Folge | 4 · Antrag eingegangen → Pruefung → Genehmigung → Genehmigung |
| zusätzliche Kante | Genehmigung → Genehmigung (1) |
| Summe DFG-Kanten | 11 |
| Selbsttest | 16 − 5 = 11 ✓ |
| Events je Case: Median / ⌀ | 4 / 3,2 |

Die Case-Dauern ändern sich nicht — das Duplikat trägt keinen neuen Zeitpunkt bei.
