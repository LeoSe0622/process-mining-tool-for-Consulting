"""Lokale Weboberfläche — Phase 4.

Ein kleiner Server auf Basis von ``http.server``, damit man den Report nicht mehr
von Hand aus ``output/`` zusammensuchen muss: Pfad eintippen, absenden, alles auf
einer Seite — Kennzahlen, beide Prozessbilder und Download-Links.

Bewusst ohne Framework, konsistent mit der Linie des Projekts: keine
Fremdpakete. ``http.server`` reicht für einen Server, der nur auf 127.0.0.1
lauscht und von einer Person bedient wird.

Die Analyse selbst wird **nicht** nachgebaut. ``/analyze`` ruft
:func:`src.main.run` auf — dieselbe Pipeline wie die Kommandozeile, mit
denselben Ausgabedateien in ``output/``. Diese Seite ist eine zusätzliche
Ansicht, kein zweiter Rechenweg.

Start::

    python -m src.webapp
"""

from __future__ import annotations

import argparse
import html
import os
import shutil
import socket
import sys
import tempfile
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

if __package__ in (None, ""):  # erlaubt auch "python src/webapp.py"
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.anomalies import all_outliers
from src.discovery import top_transitions
from src.ingest import RULE_DESCRIPTIONS, EventLogError
from src.main import (
    DEFAULT_INPUT,
    DEFAULT_OUTPUT_DIR,
    PROJECT_ROOT,
    Analysis,
    AnalysisConfig,
    DfgCompletenessError,
    run,
)
from src.mapping import MappingError
from src.metrics import format_duration, format_number

DEFAULT_PORT = 8420
HOST = "127.0.0.1"

# Obergrenze für hochgezogene Dateien. Ein Event-Log ist Text; 64 MB sind sehr
# großzügig und verhindern zugleich, dass ein Fehlgriff den Arbeitsspeicher füllt.
MAX_UPLOAD_BYTES = 64 * 1024 * 1024
ERLAUBTE_ENDUNGEN = {".csv", ".txt", ".tsv", ".log"}
# Wie viel von einer abgelehnten Anfrage höchstens weggelesen wird, damit die
# Fehlermeldung den Client noch erreicht (siehe Handler._verwerfe_rumpf).
DRAIN_LIMIT = 256 * 1024 * 1024

# Welche Dateitypen mit welchem Content-Type ausgeliefert werden.
CONTENT_TYPES = {
    ".txt": "text/plain; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".svg": "image/svg+xml; charset=utf-8",
    ".dot": "text/plain; charset=utf-8",
}

STYLE = """
:root {
  --rahmen: #cfd8dc; --text: #263238; --gedaempft: #607d8b; --flaeche: #ffffff;
  --hintergrund: #eceff1; --akzent: #1a237e; --gruen: #2e7d32; --rot: #c62828;
  --gelb: #f9a825; --grau: #9e9e9e;
}
* { box-sizing: border-box; }
body { margin: 0; padding: 0 0 3rem; background: var(--hintergrund);
  color: var(--text); font-family: "Segoe UI", Helvetica, Arial, sans-serif;
  font-size: 15px; line-height: 1.5; }
header { background: var(--akzent); color: #fff; padding: 1.4rem 2rem; }
header h1 { margin: 0; font-size: 1.35rem; }
header p { margin: .35rem 0 0; opacity: .85; font-size: .9rem; }
main { max-width: 1180px; margin: 0 auto; padding: 0 1.5rem; }
section { background: var(--flaeche); border: 1px solid var(--rahmen);
  border-radius: 8px; margin-top: 1.5rem; padding: 1.25rem 1.5rem; }
section > h2 { margin: 0 0 .9rem; font-size: 1.05rem; color: var(--akzent);
  border-bottom: 2px solid var(--hintergrund); padding-bottom: .45rem; }
table { border-collapse: collapse; width: 100%; font-size: .88rem; }
th, td { text-align: left; padding: .4rem .6rem; border-bottom: 1px solid var(--hintergrund); }
th { background: #f5f7f8; font-weight: 600; color: var(--gedaempft);
  text-transform: uppercase; font-size: .72rem; letter-spacing: .04em; }
td.zahl, th.zahl { text-align: right; font-variant-numeric: tabular-nums; }
tr:last-child td { border-bottom: none; }
.karten { display: flex; flex-wrap: wrap; gap: .75rem; }
.karte { flex: 1 1 130px; background: #f5f7f8; border-radius: 6px; padding: .7rem .9rem; }
.karte .wert { font-size: 1.5rem; font-weight: 600; color: var(--akzent);
  font-variant-numeric: tabular-nums; }
.karte .beschriftung { font-size: .74rem; color: var(--gedaempft);
  text-transform: uppercase; letter-spacing: .04em; }
.pruefung { border-left: 5px solid var(--gruen); background: #f1f8f2;
  padding: .8rem 1rem; border-radius: 5px; }
.pruefung.fehler { border-left-color: var(--rot); background: #fdf1f1; }
.pruefung code { font-size: .9rem; }
.bild { overflow-x: auto; }
.bild svg { max-width: 100%; height: auto; display: block; }
form { display: flex; gap: .6rem; flex-wrap: wrap; }
input[type=text] { flex: 1 1 420px; padding: .6rem .7rem; font-size: .95rem;
  border: 1px solid var(--rahmen); border-radius: 5px; font-family: inherit; }
button { padding: .6rem 1.4rem; font-size: .95rem; border: none; border-radius: 5px;
  background: var(--akzent); color: #fff; cursor: pointer; font-family: inherit; }
button:hover { background: #303f9f; }
a { color: var(--akzent); }
.dateien { display: flex; flex-wrap: wrap; gap: .5rem; list-style: none;
  margin: 0; padding: 0; }
.dateien li a { display: inline-block; padding: .35rem .7rem; background: #f5f7f8;
  border: 1px solid var(--rahmen); border-radius: 5px; text-decoration: none;
  font-size: .84rem; }
.dateien li a:hover { background: #e8eaf6; }
.hinweis { color: var(--gedaempft); font-size: .85rem; }
.ablage { border: 2px dashed #b0bec5; border-radius: 8px; padding: 1.6rem 1rem;
  text-align: center; cursor: pointer; background: #fafbfc; transition: .15s;
  margin-bottom: 1rem; }
.ablage:hover { border-color: var(--akzent); background: #f4f5fd; }
.ablage.bereit { border-color: var(--akzent); background: #e8eaf6;
  border-style: solid; }
.ablage.laedt { border-color: var(--gruen); background: #f1f8f2; cursor: progress; }
.ablage.fehler { border-color: var(--rot); background: #fdf1f1; }
.ablage .symbol { font-size: 1.7rem; line-height: 1; }
.ablage .zonetext { display: block; margin-top: .5rem; font-weight: 600; }
.ablage .zonehinweis { display: block; margin-top: .25rem; font-size: .82rem;
  color: var(--gedaempft); }
.trenner { text-align: center; color: var(--gedaempft); font-size: .8rem;
  text-transform: uppercase; letter-spacing: .06em; margin: .2rem 0 .8rem; }
.ampel { display: inline-block; width: 10px; height: 10px; border-radius: 2px;
  margin-right: .4rem; vertical-align: baseline; }
.fehlerkasten { border-left: 5px solid var(--rot); background: #fdf1f1;
  padding: 1rem 1.2rem; border-radius: 5px; }
.fehlerkasten h2 { margin-top: 0; color: var(--rot); }
footer { max-width: 1180px; margin: 2rem auto 0; padding: 0 1.5rem;
  color: var(--gedaempft); font-size: .82rem; }
"""


def e(text: object) -> str:
    """HTML-Escape für alles, was aus den Daten kommt.

    Aktivitätsnamen stammen aus einer fremden Datei und können ``<`` oder ``&``
    enthalten. Ohne Escaping zerbräche das die Seite — oder schlimmer.
    """
    return html.escape(str(text), quote=True)


# --- Seitengerüst -----------------------------------------------------------


def _seite(titel: str, untertitel: str, inhalt: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titel)}</title>
<style>{STYLE}</style>
</head>
<body>
<header>
  <h1>{e(titel)}</h1>
  <p>{e(untertitel)}</p>
</header>
<main>
{inhalt}
</main>
<footer>
  Läuft lokal auf {HOST} — es werden keine Daten übertragen.
  Alle Dateien liegen zusätzlich im Ordner <code>output/</code>.
</footer>
<script>{SKRIPT}</script>
</body>
</html>
"""


def _formular(pfad: str = "", fehler: str | None = None) -> str:
    vorgabe = pfad or str(DEFAULT_INPUT)
    fehlerblock = ""
    if fehler:
        fehlerblock = f"""
<section class="fehlerkasten">
  <h2>Das hat nicht geklappt</h2>
  <p>{fehler}</p>
</section>"""
    endungen = ", ".join(sorted(ERLAUBTE_ENDUNGEN))
    return f"""
<section>
  <h2>Event-Log auswählen</h2>
  <div class="ablage" id="ablage" tabindex="0" role="button"
       aria-label="Datei hierher ziehen oder klicken zum Auswählen">
    <span class="symbol">⇩</span>
    <span class="zonetext">Datei hierher ziehen</span>
    <span class="zonehinweis">oder klicken, um eine Datei auszuwählen
      ({e(endungen)}, max. {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)</span>
  </div>
  <input type="file" id="dateiwahl" accept=".csv,.txt,.tsv,.log" hidden>
  <p class="trenner">oder Pfad eingeben</p>
  <form action="/analyze" method="get">
    <input type="text" name="path" value="{e(vorgabe)}"
           placeholder="z. B. data\\mein_log.csv">
    <button type="submit">Analysieren</button>
  </form>
  <p class="hinweis">
    Gebraucht werden die Rollen <code>case_id</code>, <code>activity</code>,
    <code>timestamp</code>. Spaltennamen, Trennzeichen und Kodierung werden
    automatisch erkannt. Relative Pfade beziehen sich auf den Projektordner.
    Hineingezogene Dateien werden nur für diese Auswertung zwischengespeichert —
    Ihr Original bleibt unberührt.
  </p>
</section>{fehlerblock}"""


# Kleines Skript ohne Framework: Ziehen-und-Ablegen sowie der Dateiauswahl-Dialog
# schicken den Dateiinhalt an /upload. Der Server legt ihn ab und antwortet mit
# dem Pfad; danach wird die normale Analyse-Adresse aufgerufen. Dadurch bleibt
# die Ergebnisseite eine ganz gewöhnliche URL — mit Verlauf und Zurück-Taste.
SKRIPT = """
(function () {
  var ablage = document.getElementById('ablage');
  var auswahl = document.getElementById('dateiwahl');
  if (!ablage || !auswahl) { return; }

  var text = ablage.querySelector('.zonetext');
  var hinweis = ablage.querySelector('.zonehinweis');
  var standardText = text.textContent;
  var standardHinweis = hinweis.textContent;

  function zustand(klasse, ueberschrift, unterzeile) {
    ablage.className = 'ablage' + (klasse ? ' ' + klasse : '');
    text.textContent = ueberschrift;
    hinweis.textContent = unterzeile;
  }

  function senden(datei) {
    if (!datei) { return; }
    zustand('laedt', datei.name + ' wird analysiert …', 'Einen Moment bitte.');
    fetch('/upload?name=' + encodeURIComponent(datei.name), {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: datei
    }).then(function (antwort) {
      return antwort.text().then(function (koerper) {
        if (!antwort.ok) { throw new Error(koerper || ('HTTP ' + antwort.status)); }
        return koerper;
      });
    }).then(function (pfad) {
      window.location.href = '/analyze?path=' + encodeURIComponent(pfad);
    }).catch(function (fehler) {
      zustand('fehler', 'Das hat nicht geklappt', String(fehler.message || fehler));
    });
  }

  ['dragenter', 'dragover'].forEach(function (name) {
    ablage.addEventListener(name, function (ereignis) {
      ereignis.preventDefault();
      zustand('bereit', 'Loslassen zum Analysieren', standardHinweis);
    });
  });
  ['dragleave', 'dragend'].forEach(function (name) {
    ablage.addEventListener(name, function (ereignis) {
      // Beim Wechsel zwischen den Kindelementen feuert dragleave ebenfalls.
      // Ohne diese Prüfung flackert die Fläche bei jeder Mausbewegung.
      if (ereignis.relatedTarget && ablage.contains(ereignis.relatedTarget)) { return; }
      zustand('', standardText, standardHinweis);
    });
  });
  ablage.addEventListener('drop', function (ereignis) {
    ereignis.preventDefault();
    var dateien = ereignis.dataTransfer && ereignis.dataTransfer.files;
    senden(dateien && dateien[0]);
  });

  ablage.addEventListener('click', function () { auswahl.click(); });
  ablage.addEventListener('keydown', function (ereignis) {
    if (ereignis.key === 'Enter' || ereignis.key === ' ') {
      ereignis.preventDefault();
      auswahl.click();
    }
  });
  auswahl.addEventListener('change', function () { senden(auswahl.files[0]); });

  // Ein Fehlgriff neben die Ablagefläche soll nicht dazu führen, dass der
  // Browser die Datei einfach anzeigt und die Seite verlässt.
  ['dragover', 'drop'].forEach(function (name) {
    window.addEventListener(name, function (ereignis) {
      if (!ablage.contains(ereignis.target)) { ereignis.preventDefault(); }
    });
  });
})();
"""


def start_page(pfad: str = "", fehler: str | None = None) -> str:
    return _seite(
        "Process-Mining-Tool",
        "Prozessablauf rekonstruieren, Kennzahlen berechnen, Anomalien finden",
        _formular(pfad, fehler),
    )


# --- Bausteine für die Ergebnisseite ----------------------------------------


def _tabelle(kopf: list[str], zeilen: list[list[str]], zahl_ab: int = 1) -> str:
    """Baut eine HTML-Tabelle; Spalten ab ``zahl_ab`` werden rechtsbündig gesetzt."""
    if not zeilen:
        return '<p class="hinweis">keine Einträge</p>'
    kopfzellen = "".join(
        f'<th class="zahl">{e(name)}</th>' if index >= zahl_ab else f"<th>{e(name)}</th>"
        for index, name in enumerate(kopf)
    )
    körper = []
    for zeile in zeilen:
        zellen = "".join(
            f'<td class="zahl">{wert}</td>' if index >= zahl_ab else f"<td>{wert}</td>"
            for index, wert in enumerate(zeile)
        )
        körper.append(f"<tr>{zellen}</tr>")
    return (
        f"<table><thead><tr>{kopfzellen}</tr></thead>"
        f"<tbody>{''.join(körper)}</tbody></table>"
    )


def _karten(analysis: Analysis) -> str:
    ingest = analysis.ingest
    werte = [
        (ingest.case_count, "Fälle"),
        (ingest.valid_events, "gültige Events"),
        (len(analysis.dfg), "Übergänge"),
        (analysis.variants.variant_count, "Varianten"),
        (len(ingest.issues), "Befunde"),
    ]
    karten = "".join(
        f'<div class="karte"><div class="wert">{wert}</div>'
        f'<div class="beschriftung">{e(text)}</div></div>'
        for wert, text in werte
    )
    return f'<div class="karten">{karten}</div>'


def _abschnitt_mengengeruest(analysis: Analysis) -> str:
    ingest = analysis.ingest
    zeilen = [
        ["gelesene Datenzeilen", str(ingest.total_rows)],
        ["davon ungültig (V01, V03, V06)", str(ingest.invalid_rows)],
        ["davon exakte Duplikate (V04)", str(ingest.duplicate_rows)],
        ["gültige Events in der Analyse", str(ingest.valid_events)],
        ["Cases", str(ingest.case_count)],
        ["Cases mit nur einem Event (V05)", str(len(ingest.single_event_cases))],
    ]
    check = analysis.check
    zustand = "" if check.ok else " fehler"
    ergebnis = "BESTANDEN" if check.ok else "FEHLGESCHLAGEN"
    return f"""
<section>
  <h2>1. Mengengerüst und Selbsttest</h2>
  {_karten(analysis)}
  <p></p>
  {_tabelle(["Größe", "Wert"], zeilen)}
  <p></p>
  <div class="pruefung{zustand}">
    <strong>DFG-Selbsttest: {ergebnis}</strong><br>
    <code>{e(check.formula)}</code><br>
    <span class="hinweis">Ein Case mit n Events hat genau n−1 Übergänge —
    geht die Summe nicht auf, fehlt ein Event oder ein Case ist falsch sortiert.</span>
  </div>
  <p></p>
  <p class="hinweis">
    Quelle: <code>{e(ingest.source)}</code><br>
    Mapping: <code>{e(ingest.mapping.describe())}</code><br>
    Trennzeichen: <code>{e(repr(ingest.delimiter))}</code>, Kodierung:
    <code>{e(ingest.encoding)}</code>
  </p>
</section>"""


def _abschnitt_uebergaenge(analysis: Analysis) -> str:
    summe = sum(analysis.dfg.values())
    zeilen = [
        [
            str(rang),
            f"{e(a)} → {e(b)}",
            str(anzahl),
            format_number(anzahl / summe * 100) + " %",
        ]
        for rang, ((a, b), anzahl) in enumerate(
            top_transitions(analysis.dfg, analysis.config.top), start=1
        )
    ]
    return f"""
<section>
  <h2>2. Häufigste Übergänge</h2>
  {_tabelle(["#", "Übergang", "Anzahl", "Anteil"], zeilen, zahl_ab=2)}
  <p class="hinweis">{len(analysis.dfg)} verschiedene Kanten,
  Summe aller Häufigkeiten: {summe}</p>
</section>"""


def _abschnitt_varianten(analysis: Analysis) -> str:
    varianten = analysis.variants
    happy = varianten.happy_path
    if happy is None:
        return '<section><h2>3. Prozessvarianten</h2><p class="hinweis">keine Fälle</p></section>'

    zeilen = [
        [
            str(rang),
            e(variante.as_text()),
            str(variante.count),
            format_number(varianten.share(variante) * 100) + " %",
            str(variante.length),
        ]
        for rang, variante in enumerate(varianten.variants[: analysis.config.top], start=1)
    ]
    hinweis = ""
    if varianten.happy_path_is_tied:
        hinweis = (
            '<p class="hinweis"><strong>Achtung:</strong> mindestens eine weitere '
            "Variante ist gleich häufig — der Happy Path ist nicht eindeutig.</p>"
        )
    spitze = min(3, varianten.variant_count)
    return f"""
<section>
  <h2>3. Prozessvarianten</h2>
  <div class="pruefung">
    <strong>Happy Path — {happy.count} von {varianten.case_count} Fällen
    ({format_number(varianten.share(happy) * 100)} %)</strong><br>
    {e(happy.as_text())}
  </div>
  {hinweis}
  <p></p>
  {_tabelle(["#", "Variante", "Fälle", "Anteil", "Länge"], zeilen, zahl_ab=2)}
  <p class="hinweis">Die häufigsten {spitze} Varianten decken
  {format_number(varianten.coverage(spitze) * 100)} % aller Fälle ab.</p>
</section>"""


def _abschnitt_rework(analysis: Analysis) -> str:
    gesamt = analysis.ingest.case_count
    zeilen = [
        [
            e(befund.activity),
            str(befund.case_count),
            format_number(befund.case_count / gesamt * 100) + " %" if gesamt else "—",
            str(befund.repetitions),
            e(", ".join(befund.cases)),
        ]
        for befund in analysis.rework
    ]
    return f"""
<section>
  <h2>4. Rework</h2>
  <p class="hinweis">Dieselbe Aktivität kommt im Fall erneut vor, ohne direkt
  hintereinander zu stehen. Direkte Wiederholungen zählen nicht als Rücksprung.</p>
  {_tabelle(["Aktivität", "Fälle", "Anteil", "Rücksprünge", "betroffene Fälle"], zeilen)}
</section>"""


def _abschnitt_wartezeiten(analysis: Analysis) -> str:
    config = analysis.config
    zeilen = []
    for stats in analysis.waiting:
        a, b = stats.transition
        bewertet = stats.evaluated
        zeilen.append(
            [
                f"{e(a)} → {e(b)}",
                str(stats.observations),
                e(format_duration(stats.median)),
                e(format_duration(stats.threshold)) if bewertet else "n. b.",
                str(stats.outlier_count) if bewertet else "—",
            ]
        )

    ausreisser = all_outliers(analysis.waiting)
    einzeln = [
        [
            f"{e(b.transition[0])} → {e(b.transition[1])}",
            e(b.case_id),
            e(format_duration(b.seconds)),
            f"{b.from_line} → {b.to_line}",
        ]
        for b in ausreisser
    ]
    return f"""
<section>
  <h2>5. Wartezeit-Ausreißer</h2>
  <p class="hinweis">Ausreißer ist alles über dem
  {format_number(config.percentile, 0)}. Perzentil <em>der jeweiligen Kante</em>.
  Kanten mit weniger als {config.min_observations} Beobachtungen werden nicht
  bewertet („n. b.") — dort wäre das Perzentil praktisch das Maximum.</p>
  {_tabelle(["Kante", "n", "Median", "Schwelle", "Ausreißer"], zeilen)}
  <h2 style="margin-top:1.4rem">Die Ausreißer im Einzelnen</h2>
  {_tabelle(["Kante", "Fall", "Wartezeit", "Quellzeilen"], einzeln)}
</section>"""


def _abschnitt_seltene_pfade(analysis: Analysis) -> str:
    schwelle = format_number(analysis.config.rare_threshold * 100)
    zeilen = [
        [
            f"{e(p.transition[0])} → {e(p.transition[1])}",
            str(p.case_count),
            format_number(p.share * 100) + " %",
            str(p.occurrences),
        ]
        for p in analysis.rare
    ]
    if zeilen:
        inhalt = _tabelle(["Kante", "Fälle", "Anteil", "Vorkommen"], zeilen)
    else:
        noetig = int(1 / analysis.config.rare_threshold) + 1 if analysis.config.rare_threshold else 0
        inhalt = (
            f'<p class="hinweis">Kein Befund. Bei {analysis.ingest.case_count} Fällen '
            f"kann keine Kante unter {schwelle} % liegen — dafür wären mindestens "
            f"{noetig} Fälle nötig.</p>"
        )
    return f"""
<section>
  <h2>6. Seltene Pfade (unter {schwelle} % der Fälle)</h2>
  <p class="hinweis">Gemessen in Fällen, nicht in Häufigkeiten: eine Kante, die in
  einem einzigen Fall mehrfach auftritt, bleibt ein Sonderweg dieses Falls.</p>
  {inhalt}
</section>"""


def _abschnitt_cases(analysis: Analysis) -> str:
    zeilen = [
        [
            e(case.case_id),
            str(case.event_count),
            e(f"{case.first_timestamp:%Y-%m-%d %H:%M}"),
            e(f"{case.last_timestamp:%Y-%m-%d %H:%M}"),
            e(format_duration(case.duration_seconds)),
        ]
        for case in sorted(
            analysis.metrics.cases, key=lambda c: c.duration_seconds, reverse=True
        )
    ]
    dauer = analysis.metrics.duration_seconds
    verteilung = ""
    if dauer is not None:
        verteilung = (
            f'<p class="hinweis">Dauer — Minimum {format_duration(dauer.minimum)}, '
            f"Median {format_duration(dauer.median)}, "
            f"Durchschnitt {format_duration(dauer.mean)}, "
            f"Maximum {format_duration(dauer.maximum)}</p>"
        )
    return f"""
<section>
  <h2>7. Fälle im Detail</h2>
  {verteilung}
  {_tabelle(["Fall", "Events", "Start", "Ende", "Dauer"], zeilen)}
</section>"""


def _abschnitt_befunde(analysis: Analysis) -> str:
    ingest = analysis.ingest
    nach_regel = ingest.issues_by_rule()
    uebersicht = [
        [regel, RULE_DESCRIPTIONS[regel], str(nach_regel.get(regel, 0))]
        for regel in sorted(RULE_DESCRIPTIONS)
    ]
    einzeln = [
        [
            issue.rule,
            str(issue.line_no) if issue.line_no is not None else "—",
            e(issue.message),
        ]
        for issue in ingest.issues
    ]
    return f"""
<section>
  <h2>8. Validierungsbefunde</h2>
  <p class="hinweis">Ungültige Zeilen werden nie stillschweigend verworfen. Sie
  verändern das Prozessbild: fällt ein Event in der Mitte aus, entsteht eine Kante
  zwischen zwei Schritten, die real nie aufeinanderfolgten.</p>
  {_tabelle(["Regel", "Bedeutung", "Anzahl"], uebersicht, zahl_ab=2)}
  <h2 style="margin-top:1.4rem">Einzelbefunde ({len(ingest.issues)})</h2>
  {_tabelle(["Regel", "Zeile", "Meldung"], einzeln, zahl_ab=99)}
</section>"""


def _abschnitt_bilder(dateien: dict[str, Path]) -> str:
    """Bettet beide SVGs direkt ein — kein <img src>, damit die Seite eigenständig ist."""
    bloecke = []
    for schluessel, titel, erklaerung in (
        (
            "prozesslandkarte",
            "Prozesslandkarte",
            "Kantendicke = Häufigkeit. Ampelfarbe nach Wartezeit: "
            "grün schneller als der Gesamtmedian, gelb langsamer, rot mit Ausreißer, "
            "grau nicht bewertbar.",
        ),
        (
            "varianten_vergleich",
            "Variantenvergleich",
            "Happy Path links, daneben die häufigsten Abweichungen. "
            "Orange = Schritt, den der Happy Path nicht hat.",
        ),
    ):
        pfad = dateien.get(schluessel)
        if pfad is None or not pfad.is_file():
            continue
        # Das SVG wird unverändert eingesetzt: es stammt aus src/svgexport.py,
        # ist also kein Fremdinhalt, und alle Texte darin sind dort bereits maskiert.
        bloecke.append(
            f'<section><h2>{e(titel)}</h2>'
            f'<p class="hinweis">{e(erklaerung)}</p>'
            f'<div class="bild">{pfad.read_text(encoding="utf-8")}</div></section>'
        )
    return "".join(bloecke)


def _abschnitt_downloads(output_dir: Path) -> str:
    dateien = sorted(p.name for p in output_dir.iterdir() if p.is_file())
    eintraege = "".join(
        f'<li><a href="/download/{e(name)}" download>{e(name)}</a></li>'
        for name in dateien
    )
    return f"""
<section>
  <h2>Dateien in output/</h2>
  <ul class="dateien">{eintraege}</ul>
  <p class="hinweis">Dieselben Dateien wie beim Aufruf über die Kommandozeile.</p>
</section>"""


def result_page(ergebnis, output_dir: Path) -> str:
    """Baut die Ergebnisseite aus einem abgeschlossenen Lauf."""
    analysis = ergebnis.analysis
    inhalt = "".join(
        [
            _formular(str(analysis.ingest.source)),
            _abschnitt_mengengeruest(analysis),
            _abschnitt_bilder(ergebnis.files),
            _abschnitt_uebergaenge(analysis),
            _abschnitt_varianten(analysis),
            _abschnitt_rework(analysis),
            _abschnitt_wartezeiten(analysis),
            _abschnitt_seltene_pfade(analysis),
            _abschnitt_cases(analysis),
            _abschnitt_befunde(analysis),
            _abschnitt_downloads(output_dir),
            '<section><a href="/">← Neue Datei analysieren</a></section>',
        ]
    )
    return _seite(
        "Process-Mining-Tool",
        f"{analysis.ingest.case_count} Fälle · {analysis.ingest.valid_events} Events · "
        f"{analysis.variants.variant_count} Varianten",
        inhalt,
    )


# --- Server -----------------------------------------------------------------


def sicherer_dateiname(roh: str) -> str | None:
    """Macht aus einem vom Browser gemeldeten Namen einen unbedenklichen Dateinamen.

    Der Name kommt vom Client und ist damit nichts, worauf man sich verlassen
    darf. Drei Stufen: nur den Basisnamen behalten (ein mitgeschickter Pfad wird
    weggeschnitten), Endung gegen eine Positivliste prüfen, und übrige Zeichen
    auf einen harmlosen Vorrat beschränken. Gibt None zurück, wenn nichts
    Brauchbares übrig bleibt.
    """
    name = unquote(roh or "").strip().replace("\\", "/")
    name = name.split("/")[-1]
    if not name or name.startswith(".") or ".." in name:
        return None
    if Path(name).suffix.lower() not in ERLAUBTE_ENDUNGEN:
        return None
    erlaubt = " ._-()[]"
    gesaeubert = "".join(z for z in name if z.isalnum() or z in erlaubt).strip()
    if not gesaeubert or gesaeubert.startswith("."):
        return None
    return gesaeubert


class ProcessMiningServer(HTTPServer):
    """HTTPServer, der Ausgabeordner und Einstellungen an die Handler weitergibt.

    Zur Portbelegung: ``HTTPServer`` setzt standardmäßig ``SO_REUSEADDR``. Unter
    Windows bedeutet das etwas anderes als unter Linux — dort darf sich ein
    zweiter Prozess auf einen Port setzen, der bereits *lauscht*. Ein zweiter
    Serverstart würde dann klaglos durchgehen, während die Anfragen weiter beim
    ersten Server landen. Deshalb hier ``SO_EXCLUSIVEADDRUSE``: der zweite Start
    scheitert sauber und der Nutzer bekommt die Meldung, dass der Port belegt ist.
    """

    allow_reuse_address = os.name != "nt"

    def __init__(self, adresse, handler, output_dir: Path, config: AnalysisConfig, quiet=False):
        self.output_dir = Path(output_dir)
        self.config = config
        self.quiet = quiet
        # Hineingezogene Dateien landen in einem Ordner, der nur so lange lebt wie
        # der Server. Das Original des Nutzers bleibt unangetastet, und im Projekt
        # sammeln sich keine Kopien an.
        self.upload_dir = Path(tempfile.mkdtemp(prefix="process-mining-upload-"))
        super().__init__(adresse, handler)

    def server_bind(self) -> None:
        if os.name == "nt":  # muss vor dem bind() gesetzt sein
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def server_close(self) -> None:
        super().server_close()
        shutil.rmtree(self.upload_dir, ignore_errors=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "ProcessMiningTool/4.0"

    # --- Hilfen ---------------------------------------------------------
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        if not getattr(self.server, "quiet", False):
            print(f"  {self.address_string()} {format % args}", flush=True)

    def _sende_text(self, inhalt: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        daten = inhalt.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    def _sende_html(self, inhalt: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        daten = inhalt.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    # --- Routing --------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - von BaseHTTPRequestHandler vorgegeben
        zerlegt = urlparse(self.path)
        pfad = unquote(zerlegt.path)

        if pfad == "/":
            self._sende_html(start_page())
        elif pfad == "/analyze":
            self._analyse(parse_qs(zerlegt.query))
        elif pfad.startswith("/download/"):
            self._download(pfad[len("/download/") :])
        elif pfad == "/favicon.ico":
            self.send_response(HTTPStatus.NO_CONTENT)
            self.end_headers()
        else:
            self._sende_html(
                start_page(fehler=f"Unbekannte Adresse: {e(pfad)}"),
                HTTPStatus.NOT_FOUND,
            )

    def _verwerfe_rumpf(self, laenge: int) -> None:
        """Liest den Anfragerumpf weg, bevor eine Ablehnung gesendet wird.

        Antwortet man, ohne den Rumpf zu lesen, sendet der Client noch Daten in
        eine Verbindung, die gleich geschlossen wird — Windows quittiert das mit
        einem Verbindungsabbruch, und im Browser erscheint ein Netzwerkfehler
        statt der eigentlichen Meldung. Begrenzt, damit ein absurd großer Rumpf
        den Server nicht beschäftigt.
        """
        offen = min(max(laenge, 0), DRAIN_LIMIT)
        while offen > 0:
            block = self.rfile.read(min(65536, offen))
            if not block:
                return
            offen -= len(block)

    def do_POST(self) -> None:  # noqa: N802 - von BaseHTTPRequestHandler vorgegeben
        zerlegt = urlparse(self.path)
        if unquote(zerlegt.path) == "/upload":
            self._upload(parse_qs(zerlegt.query))
            return
        try:
            laenge = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            laenge = 0
        self._verwerfe_rumpf(laenge)  # sonst bricht die Verbindung vor der Antwort ab
        self._sende_text("Unbekannte Adresse.", HTTPStatus.NOT_FOUND)

    # --- /upload --------------------------------------------------------
    def _upload(self, parameter: dict[str, list[str]]) -> None:
        """Nimmt eine hineingezogene Datei entgegen und antwortet mit ihrem Pfad.

        Der Browser schickt den reinen Dateiinhalt im Rumpf — kein Multipart.
        Das spart einen eigenen Parser (das Modul ``cgi`` gibt es seit Python 3.13
        nicht mehr) und macht die Prüfung überschaubar: Länge, Endung, Name.

        Geantwortet wird nur mit dem Ablagepfad; die Analyse läuft danach über die
        gewohnte Adresse ``/analyze``. Dadurch bleibt die Ergebnisseite eine
        normale URL mit funktionierender Zurück-Taste.
        """
        try:
            laenge = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            laenge = -1

        name = sicherer_dateiname((parameter.get("name") or [""])[0])
        if name is None:
            self._verwerfe_rumpf(laenge)
            self._sende_text(
                "Dieser Dateityp wird nicht unterstützt. Erlaubt sind: "
                + ", ".join(sorted(ERLAUBTE_ENDUNGEN)),
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
            )
            return

        if laenge <= 0:
            self._sende_text("Die Datei ist leer.", HTTPStatus.BAD_REQUEST)
            return
        if laenge > MAX_UPLOAD_BYTES:
            self._verwerfe_rumpf(laenge)
            grenze = MAX_UPLOAD_BYTES // (1024 * 1024)
            self._sende_text(
                f"Die Datei ist zu groß ({laenge / 1024 / 1024:.1f} MB). "
                f"Erlaubt sind bis zu {grenze} MB — größere Logs bitte über das "
                f"Pfadfeld analysieren.",
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            )
            return

        ziel = self.server.upload_dir / name
        try:
            with ziel.open("wb") as datei:
                offen = laenge
                while offen > 0:
                    block = self.rfile.read(min(65536, offen))
                    if not block:
                        break
                    datei.write(block)
                    offen -= len(block)
        except OSError as fehler:
            self._sende_text(
                f"Die Datei konnte nicht gespeichert werden: {fehler}",
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )
            return

        self._sende_text(str(ziel))

    # --- /analyze -------------------------------------------------------
    def _analyse(self, parameter: dict[str, list[str]]) -> None:
        roh = (parameter.get("path") or [""])[0].strip()
        if not roh:
            self._sende_html(start_page(fehler="Bitte einen Dateipfad angeben."))
            return

        pfad = Path(roh)
        if not pfad.is_absolute():
            pfad = PROJECT_ROOT / pfad

        # Dieselben Fehlerkategorien wie in main.py — nur als Seite statt als
        # Zeile auf stderr. Ein Traceback im Browser hilft niemandem.
        try:
            ergebnis = run(pfad, self.server.output_dir, self.server.config)
        except EventLogError as fehler:
            self._sende_html(start_page(roh, f"<strong>Das Log ist nicht lesbar.</strong><br>{e(fehler)}"))
        except MappingError as fehler:
            self._sende_html(start_page(roh, f"<strong>Konfigurationsproblem.</strong><br>{e(fehler)}"))
        except DfgCompletenessError as fehler:
            self._sende_html(
                start_page(roh, f"<strong>Selbsttest fehlgeschlagen.</strong><br>{e(fehler)}")
            )
        except OSError as fehler:
            self._sende_html(
                start_page(roh, f"<strong>Datei- oder Schreibfehler.</strong><br>{e(fehler)}")
            )
        except Exception as fehler:  # noqa: BLE001 - letzte Auffanglinie
            self._sende_html(
                start_page(
                    roh,
                    "<strong>Unerwarteter Fehler.</strong><br>"
                    f"{e(type(fehler).__name__)}: {e(fehler)}",
                )
            )
        else:
            self._sende_html(result_page(ergebnis, self.server.output_dir))

    # --- /download ------------------------------------------------------
    def _download(self, name: str) -> None:
        """Liefert eine Datei aus output/ — und nur von dort.

        Zwei Sperren hintereinander: der Name darf keinen Pfadtrenner und kein
        ``..`` enthalten, und er muss anschließend exakt in der Liste der
        tatsächlich vorhandenen Dateien in ``output/`` stehen. Damit ist kein
        Ausbruch aus dem Ordner möglich, auch nicht über kodierte Zeichen —
        entschlüsselt wird vor der Prüfung.
        """
        output_dir: Path = self.server.output_dir
        if not name or "/" in name or "\\" in name or ".." in name or name.startswith("."):
            self._sende_html(
                start_page(fehler=f"Unzulässiger Dateiname: {e(name)}"),
                HTTPStatus.FORBIDDEN,
            )
            return

        erlaubt = {p.name for p in output_dir.iterdir() if p.is_file()} if output_dir.is_dir() else set()
        if name not in erlaubt:
            self._sende_html(
                start_page(fehler=f"Datei nicht gefunden: {e(name)}"),
                HTTPStatus.NOT_FOUND,
            )
            return

        ziel = output_dir / name
        daten = ziel.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header(
            "Content-Type", CONTENT_TYPES.get(ziel.suffix, "application/octet-stream")
        )
        self.send_header("Content-Length", str(len(daten)))
        self.send_header("Content-Disposition", f'attachment; filename="{ziel.name}"')
        self.end_headers()
        self.wfile.write(daten)


def create_server(
    port: int = DEFAULT_PORT,
    output_dir: Path | str = DEFAULT_OUTPUT_DIR,
    config: AnalysisConfig | None = None,
    quiet: bool = False,
) -> ProcessMiningServer:
    """Erzeugt den Server. ``port=0`` sucht sich einen freien Port (für Tests)."""
    return ProcessMiningServer(
        (HOST, port), Handler, Path(output_dir), config or AnalysisConfig(), quiet
    )


def serve_in_thread(server: ProcessMiningServer) -> threading.Thread:
    """Startet den Server im Hintergrund — für Tests und eingebettete Nutzung."""
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


# --- CLI --------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="process-mining-tool-web",
        description="Startet die lokale Weboberfläche des Process-Mining-Tools.",
    )
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT, help=f"Port (Default: {DEFAULT_PORT})"
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help=f"Zielordner für die Ergebnisdateien (Default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="den Browser nicht automatisch öffnen"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):  # pragma: no cover
            pass

    args = parse_args(argv)
    try:
        server = create_server(args.port, Path(args.output_dir))
    except OSError as fehler:
        belegt = getattr(fehler, "errno", None) in (48, 98, 10048)
        if belegt:
            print(
                f"FEHLER: Port {args.port} ist bereits belegt.\n"
                f"        Läuft der Server vielleicht schon in einem anderen Fenster?\n"
                f"        Alternativ einen anderen Port wählen: "
                f"python -m src.webapp --port {args.port + 1}",
                file=sys.stderr,
            )
        else:
            print(f"FEHLER beim Start des Servers: {fehler}", file=sys.stderr)
        return 1

    adresse = f"http://{HOST}:{server.server_address[1]}/"
    # flush: die Adresse muss sofort sichtbar sein, auch wenn die Ausgabe in eine
    # Datei oder Pipe läuft — sonst hängt sie im Puffer, während der Nutzer wartet.
    print(
        "Process-Mining-Tool — lokale Weboberfläche\n"
        f"  Adresse      : {adresse}\n"
        f"  Ergebnisse   : {server.output_dir}\n"
        "  Beenden      : Strg+C\n",
        flush=True,
    )

    if not args.no_browser:
        webbrowser.open(adresse)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer beendet.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
