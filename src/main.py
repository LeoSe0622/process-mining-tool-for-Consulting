"""Orchestrierung und CLI-Einstieg.

Ablauf: Event-Log einlesen und validieren -> Directly-Follows-Graph bauen ->
Selbsttest -> Varianten, Kennzahlen und Anomalien rechnen -> Report nach
``output/`` schreiben.

Aufruf:

    python -m src.main                          # nutzt tests/testdaten.csv
    python -m src.main data/mein_log.csv
    python -m src.main data/export.csv --mapping-preset xes
    python -m src.main data/export.csv --map case_id="Case ID" --map activity=Schritt
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):  # erlaubt auch "python src/main.py"
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.anomalies import (
    DEFAULT_MIN_OBSERVATIONS,
    DEFAULT_PERCENTILE,
    DEFAULT_RARE_THRESHOLD,
    RarePath,
    ReworkFinding,
    TransitionWaitingStats,
    all_outliers,
    edge_case_coverage,
    find_rare_paths,
    find_rework,
    find_waiting_time_outliers,
)
from src.discovery import (
    DfgCheck,
    DfgCompletenessError,
    VariantAnalysis,
    activities,
    build_dfg,
    build_variants,
    end_activities,
    start_activities,
    top_transitions,
    verify_dfg,
    verify_variants,
)
from src.ingest import RULE_DESCRIPTIONS, EventLogError, IngestResult, load_event_log
from src.mapping import ColumnMapping, MappingError, PRESETS, parse_map_arguments
from src.metrics import LogMetrics, Summary, compute_metrics, format_duration
from src.visualize import write_visuals

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = PROJECT_ROOT / "tests" / "testdaten.csv"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output"
LINIE = "=" * 78
DUENN = "-" * 78


@dataclass(frozen=True)
class AnalysisConfig:
    """Alle Stellschrauben eines Laufs an einem Ort."""

    top: int = 10
    percentile: float = DEFAULT_PERCENTILE
    min_observations: int = DEFAULT_MIN_OBSERVATIONS
    rare_threshold: float = DEFAULT_RARE_THRESHOLD
    keep_duplicates: bool = False
    mapping: ColumnMapping | None = None
    auto_map: bool = True
    delimiter: str | None = None
    encoding: str | None = None
    graphics: bool = True
    variant_graphs: int = 3


@dataclass(frozen=True)
class RunResult:
    """Ergebnis eines vollständigen Laufs: Report, geschriebene Dateien, Warnungen.

    Warnungen sind Dinge, die das Ergebnis nicht ungültig machen — allen voran ein
    fehlendes Graphviz-Systemprogramm. Sie werden gesammelt statt sofort gedruckt,
    damit die Bibliothek nicht auf die Konsole schreibt.
    """

    report: str
    files: dict[str, Path]
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Analysis:
    """Das vollständige Ergebnis eines Laufs."""

    ingest: IngestResult
    dfg: Counter
    check: DfgCheck
    metrics: LogMetrics
    variants: VariantAnalysis
    rework: list[ReworkFinding]
    waiting: list[TransitionWaitingStats]
    rare: list[RarePath]
    config: AnalysisConfig = field(default_factory=AnalysisConfig)


def analyse(input_path: str | Path, config: AnalysisConfig | None = None) -> Analysis:
    """Liest ein Log ein und rechnet alles durch — ohne etwas zu schreiben."""
    einstellungen = config or AnalysisConfig()
    ingest = load_event_log(
        input_path,
        keep_duplicates=einstellungen.keep_duplicates,
        mapping=einstellungen.mapping,
        auto_map=einstellungen.auto_map,
        delimiter=einstellungen.delimiter,
        encoding=einstellungen.encoding,
    )
    dfg = build_dfg(ingest.cases)
    check = verify_dfg(dfg, ingest.cases)  # harter Vollständigkeitscheck
    varianten = build_variants(ingest.cases)
    verify_variants(varianten, ingest.cases)

    return Analysis(
        ingest=ingest,
        dfg=dfg,
        check=check,
        metrics=compute_metrics(ingest.cases),
        variants=varianten,
        rework=find_rework(ingest.cases),
        waiting=find_waiting_time_outliers(
            ingest.cases,
            p=einstellungen.percentile,
            min_observations=einstellungen.min_observations,
        ),
        rare=find_rare_paths(ingest.cases, threshold=einstellungen.rare_threshold),
        config=einstellungen,
    )


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------


def build_report(analysis: Analysis, created_at: datetime | None = None) -> str:
    """Baut den Textreport als String (damit er auch testbar ist)."""
    ingest = analysis.ingest
    config = analysis.config
    zeitpunkt = created_at or datetime.now()

    zeilen: list[str] = [
        LINIE,
        "PROCESS MINING — PROZESSREKONSTRUKTION, KENNZAHLEN UND ANOMALIEN",
        LINIE,
        f"Quelldatei      : {ingest.source}",
        f"Erstellt        : {zeitpunkt:%Y-%m-%d %H:%M:%S}",
        f"Spalten-Mapping : {ingest.mapping.describe()}",
        f"Trennzeichen    : {ingest.delimiter!r} | Kodierung: {ingest.encoding}",
        f"Duplikatzeilen  : "
        f"{'aus der Analyse entfernt' if ingest.duplicates_removed else 'beibehalten'}",
    ]
    for notiz in ingest.mapping_notes:
        zeilen.append(f"Hinweis         : {notiz}")

    zeilen += [
        "",
        "1. MENGENGERÜST",
        DUENN,
        f"  gelesene Datenzeilen           : {ingest.total_rows}",
        f"  davon ungültig (V01, V03, V06) : {ingest.invalid_rows}",
        f"  davon exakte Duplikate (V04)   : {ingest.duplicate_rows}",
        f"  gültige Events in der Analyse  : {ingest.valid_events}",
        f"  Cases                          : {ingest.case_count}",
        f"  Cases mit nur 1 Event (V05)    : {len(ingest.single_event_cases)}",
        f"  verschiedene Aktivitäten       : {len(activities(ingest.cases))}",
        f"  Prozessvarianten               : {analysis.variants.variant_count}",
        "",
        "2. DFG-SELBSTTEST (Vollständigkeitsbeweis)",
        DUENN,
        "  Ein Case mit n Events hat genau n−1 Übergänge. Über alle Cases muss",
        "  die Summe der Kantenhäufigkeiten deshalb exakt aufgehen:",
        "",
        f"    {analysis.check.formula}",
        "",
        f"  Ergebnis: {'BESTANDEN' if analysis.check.ok else 'FEHLGESCHLAGEN'}",
        "  Varianten-Selbsttest: "
        f"{sum(v.count for v in analysis.variants.variants)} einsortierte Fälle "
        f"= {ingest.case_count} Cases — BESTANDEN",
        "",
        f"3. TOP-{config.top} ÜBERGÄNGE (Directly-Follows-Graph)",
        DUENN,
    ]
    zeilen += _uebergangs_block(analysis.dfg, config.top)

    starts = start_activities(ingest.cases)
    enden = end_activities(ingest.cases)
    zeilen += [
        "",
        "4. START- UND ENDAKTIVITÄTEN",
        DUENN,
        "  Start : " + (", ".join(f"{a} ({n})" for a, n in starts.most_common()) or "—"),
        "  Ende  : " + (", ".join(f"{a} ({n})" for a, n in enden.most_common()) or "—"),
        "",
        "5. VERTEILUNG CASE-DAUER UND EVENTS JE CASE",
        DUENN,
    ]
    zeilen += _verteilungs_block(analysis.metrics.duration_seconds, analysis.metrics.event_count)

    zeilen += ["", "6. PROZESSVARIANTEN", DUENN]
    zeilen += _varianten_block(analysis.variants, config.top)

    zeilen += ["", "7. REWORK (Rücksprung auf eine bereits erledigte Aktivität)", DUENN]
    zeilen += _rework_block(analysis.rework, ingest.case_count)

    zeilen += [
        "",
        f"8. WARTEZEIT-AUSREISSER (über dem {_zahl(config.percentile, 0)}. Perzentil je Kante)",
        DUENN,
    ]
    zeilen += _wartezeit_block(analysis.waiting, config)

    zeilen += [
        "",
        f"9. SELTENE PFADE (Kanten in unter {_zahl(config.rare_threshold * 100)} % der Fälle)",
        DUENN,
    ]
    zeilen += _seltene_pfade_block(analysis.rare, analysis, config)

    zeilen += ["", "10. CASES IM DETAIL", DUENN]
    zeilen += _case_block(analysis.metrics)

    zeilen += ["", "11. VALIDIERUNGSBEFUNDE", DUENN]
    zeilen += _befund_block(ingest)

    zeilen += ["", LINIE, "Ende des Reports", LINIE, ""]
    return "\n".join(zeilen)


def _uebergangs_block(dfg: Counter, top: int) -> list[str]:
    if not dfg:
        return ["  (keine Übergänge — kein Case mit mehr als einem Event)"]

    paare = top_transitions(dfg, top)
    breite = max((len(f"{a} → {b}") for (a, b), _ in paare), default=20)
    summe = sum(dfg.values())
    zeilen = [f"  {'#':<4}{'Übergang':<{breite}}  {'Anzahl':>7}  {'Anteil':>7}"]
    for rang, ((a, b), anzahl) in enumerate(paare, start=1):
        anteil = anzahl / summe * 100 if summe else 0.0
        zeilen.append(
            f"  {rang:<4}{a + ' → ' + b:<{breite}}  {anzahl:>7}  {_zahl(anteil) + '%':>7}"
        )
    zeilen.append("")
    zeilen.append(f"  verschiedene Kanten: {len(dfg)} | Summe aller Häufigkeiten: {summe}")
    return zeilen


def _varianten_block(analyse_ergebnis: VariantAnalysis, top: int) -> list[str]:
    if not analyse_ergebnis.variants:
        return ["  (keine Cases vorhanden)"]

    happy = analyse_ergebnis.happy_path
    zeilen = [
        f"  {analyse_ergebnis.case_count} Fälle verteilen sich auf "
        f"{analyse_ergebnis.variant_count} verschiedene Varianten.",
        "",
        f"  Happy Path — häufigste Variante, {happy.count} von "
        f"{analyse_ergebnis.case_count} Fällen "
        f"({_zahl(analyse_ergebnis.share(happy) * 100)} %):",
        f"    {happy.as_text()}",
    ]
    if analyse_ergebnis.happy_path_is_tied:
        zeilen.append(
            "    ACHTUNG: mindestens eine weitere Variante ist gleich häufig — "
            "der Happy Path ist hier nicht eindeutig."
        )

    zeilen += ["", f"  {'#':<4}{'Fälle':>6}  {'Anteil':>7}  {'Länge':>5}  Variante"]
    for rang, variante in enumerate(analyse_ergebnis.variants[:top], start=1):
        anteil = analyse_ergebnis.share(variante) * 100
        zeilen.append(
            f"  {rang:<4}{variante.count:>6}  {_zahl(anteil) + '%':>7}  "
            f"{variante.length:>5}  {variante.as_text()}"
        )
    if analyse_ergebnis.variant_count > top:
        zeilen.append(f"  ... und {analyse_ergebnis.variant_count - top} weitere Varianten")

    # Die Abdeckung der Spitzenvarianten ist die eigentliche Aussage: deckt der
    # Standardprozess die Mehrheit der Fälle ab oder zerfasert er?
    spitze = min(3, analyse_ergebnis.variant_count)
    zeilen += [
        "",
        f"  Die häufigsten {spitze} Varianten decken "
        f"{_zahl(analyse_ergebnis.coverage(spitze) * 100)} % aller Fälle ab.",
    ]
    return zeilen


def _rework_block(befunde: list[ReworkFinding], case_count: int) -> list[str]:
    zeilen = [
        "  Rework = dieselbe Aktivität kommt im Fall erneut vor, ohne direkt",
        "  hintereinander zu stehen. Direkte Wiederholungen zählen nicht.",
        "",
    ]
    if not befunde:
        zeilen.append("  keine Rücksprünge gefunden")
        return zeilen

    breite = max(len(b.activity) for b in befunde)
    zeilen.append(
        f"  {'Aktivität':<{breite}}  {'Fälle':>6}  {'Anteil':>7}  "
        f"{'Rücksprünge':>11}  betroffene Fälle"
    )
    for befund in befunde:
        anteil = befund.case_count / case_count * 100 if case_count else 0.0
        faelle = ", ".join(befund.cases)
        zeilen.append(
            f"  {befund.activity:<{breite}}  {befund.case_count:>6}  "
            f"{_zahl(anteil) + '%':>7}  {befund.repetitions:>11}  {faelle}"
        )
    return zeilen


def _wartezeit_block(
    statistiken: list[TransitionWaitingStats], config: AnalysisConfig
) -> list[str]:
    if not statistiken:
        return ["  (keine Übergänge vorhanden)"]

    zeilen = [
        f"  Bewertet werden nur Kanten mit mindestens {config.min_observations} "
        f"Beobachtungen — darunter",
        "  ist ein Perzentil praktisch das Maximum und würde per Konstruktion",
        "  immer einen 'Ausreißer' liefern.",
        "",
    ]
    breite = max(len(f"{a} → {b}") for (a, b) in (s.transition for s in statistiken))
    zeilen.append(
        f"  {'Kante':<{breite}}  {'n':>3}  {'Median':>12}  "
        f"{'Schwelle':>12}  {'Ausreißer':>9}"
    )
    for stats in statistiken:
        a, b = stats.transition
        schwelle = format_duration(stats.threshold) if stats.evaluated else "n. b."
        ausreisser = str(stats.outlier_count) if stats.evaluated else "—"
        zeilen.append(
            f"  {a + ' → ' + b:<{breite}}  {stats.observations:>3}  "
            f"{format_duration(stats.median):>12}  {schwelle:>12}  {ausreisser:>9}"
        )

    ausreisser_liste = all_outliers(statistiken)
    zeilen.append("")
    if not ausreisser_liste:
        zeilen.append("  keine Ausreißer über der Schwelle")
        return zeilen

    zeilen.append(f"  {len(ausreisser_liste)} Ausreißer im Einzelnen:")
    for beobachtung in ausreisser_liste:
        a, b = beobachtung.transition
        zeilen.append(
            f"    {a} → {b} | Case {beobachtung.case_id} | "
            f"{format_duration(beobachtung.seconds)} "
            f"(Zeilen {beobachtung.from_line} -> {beobachtung.to_line})"
        )
    return zeilen


def _seltene_pfade_block(
    pfade: list[RarePath], analysis: Analysis, config: AnalysisConfig
) -> list[str]:
    zeilen = [
        "  Gemessen in Fällen, nicht in Häufigkeiten: eine Kante, die in einem",
        "  einzigen Fall mehrfach auftritt, bleibt ein Sonderweg dieses Falls.",
        "",
    ]
    if pfade:
        breite = max(len(f"{a} → {b}") for (a, b) in (p.transition for p in pfade))
        zeilen.append(f"  {'Kante':<{breite}}  {'Fälle':>6}  {'Anteil':>7}  {'Vorkommen':>9}")
        for pfad in pfade:
            a, b = pfad.transition
            zeilen.append(
                f"  {a + ' → ' + b:<{breite}}  {pfad.case_count:>6}  "
                f"{_zahl(pfad.share * 100) + '%':>7}  {pfad.occurrences:>9}"
            )
        return zeilen

    zeilen.append("  keine seltenen Pfade unter dieser Schwelle")
    seltenste = _seltenste_kante(analysis)
    if seltenste is not None:
        (a, b), faelle, gesamt = seltenste
        zeilen.append(
            f"  Zum Vergleich: die seltenste Kante ({a} → {b}) kommt in "
            f"{faelle} von {gesamt} Fällen vor ({_zahl(faelle / gesamt * 100)} %)."
        )
        zeilen.append(
            f"  Bei {gesamt} Fällen liegt die {_zahl(config.rare_threshold * 100)}-%-Schwelle "
            f"unter einem einzelnen Fall — sie greift erst ab "
            f"{_mindestfaelle(config.rare_threshold)} Fällen."
        )
    return zeilen


def _seltenste_kante(analysis: Analysis) -> tuple[tuple[str, str], int, int] | None:
    abdeckung = edge_case_coverage(analysis.ingest.cases)
    if not abdeckung:
        return None
    kante = min(abdeckung, key=lambda k: (len(abdeckung[k]), k))
    return kante, len(abdeckung[kante]), analysis.ingest.case_count


def _mindestfaelle(threshold: float) -> str:
    """Ab wie vielen Fällen kann eine Kante die Schwelle überhaupt unterschreiten?"""
    if threshold <= 0:
        return "nie"
    return str(math.floor(1 / threshold) + 1)


def _case_block(metrics: LogMetrics) -> list[str]:
    if not metrics.cases:
        return ["  (keine gültigen Cases)"]
    id_breite = max(max(len(c.case_id) for c in metrics.cases), len("Case"))
    zeilen = [f"  {'Case':<{id_breite}}  {'Events':>6}  {'Start':<19}  {'Ende':<19}  Dauer"]
    for case in sorted(metrics.cases, key=lambda c: c.duration_seconds, reverse=True):
        zeilen.append(
            f"  {case.case_id:<{id_breite}}  {case.event_count:>6}  "
            f"{case.first_timestamp:%Y-%m-%d %H:%M:%S}  "
            f"{case.last_timestamp:%Y-%m-%d %H:%M:%S}  "
            f"{format_duration(case.duration_seconds)}"
        )
    return zeilen


def _befund_block(ingest: IngestResult) -> list[str]:
    nach_regel = ingest.issues_by_rule()
    if not nach_regel:
        return ["  keine Befunde — das Log ist sauber"]

    zeilen = []
    for regel in sorted(RULE_DESCRIPTIONS):
        zeilen.append(f"  {regel:>6}  {nach_regel.get(regel, 0):>3}  {RULE_DESCRIPTIONS[regel]}")
    zeilen.append(f"  {'gesamt':>6}  {len(ingest.issues):>3}")
    zeilen.append("")
    zeilen.append("  Einzelbefunde:")
    for issue in ingest.issues:
        zeilen.append(f"    {issue}")
    return zeilen


def _zahl(wert: float, stellen: int = 1) -> str:
    """Zahl in deutscher Schreibweise: Punkt als Tausender-, Komma als Dezimaltrenner."""
    text = f"{wert:,.{stellen}f}"
    return text.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _verteilungs_block(dauer: Summary | None, events: Summary | None) -> list[str]:
    if dauer is None or events is None:
        return ["  (keine Cases vorhanden)"]
    zeilen = [f"  {'':<14}{'Case-Dauer':>26}  {'Events je Case':>16}"]
    for label, wert_d, wert_e in (
        ("Minimum", dauer.minimum, events.minimum),
        ("Maximum", dauer.maximum, events.maximum),
        ("Median", dauer.median, events.median),
        ("Durchschnitt", dauer.mean, events.mean),
    ):
        lesbar = f"{format_duration(wert_d)} ({_zahl(wert_d, 0)} s)"
        zeilen.append(f"  {label:<14}{lesbar:>26}  {_zahl(wert_e):>16}")
    return zeilen


# --------------------------------------------------------------------------
# Ausgabe
# --------------------------------------------------------------------------


def write_outputs(output_dir: Path, analysis: Analysis, report_text: str) -> dict[str, Path]:
    """Schreibt Textreport und die begleitenden CSV-Dateien nach ``output/``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ingest = analysis.ingest
    geschrieben: dict[str, Path] = {}

    report_path = output_dir / "report.txt"
    report_path.write_text(report_text, encoding="utf-8")
    geschrieben["report"] = report_path

    geschrieben["transitions"] = _write_csv(
        output_dir / "transitions.csv",
        ["from_activity", "to_activity", "count"],
        [[a, b, anzahl] for (a, b), anzahl in top_transitions(analysis.dfg, len(analysis.dfg))],
    )

    geschrieben["cases"] = _write_csv(
        output_dir / "cases.csv",
        ["case_id", "event_count", "first_timestamp", "last_timestamp", "duration_seconds"],
        [
            [
                case.case_id,
                case.event_count,
                case.first_timestamp.isoformat(sep=" "),
                case.last_timestamp.isoformat(sep=" "),
                int(case.duration_seconds),
            ]
            for case in analysis.metrics.cases
        ],
    )

    geschrieben["variants"] = _write_csv(
        output_dir / "variants.csv",
        ["rank", "case_count", "share", "length", "sequence", "cases"],
        [
            [
                rang,
                variante.count,
                round(analysis.variants.share(variante), 4),
                variante.length,
                " -> ".join(variante.sequence),
                " ".join(variante.cases),
            ]
            for rang, variante in enumerate(analysis.variants.variants, start=1)
        ],
    )

    geschrieben["rework"] = _write_csv(
        output_dir / "rework.csv",
        ["activity", "case_count", "repetitions", "cases"],
        [
            [befund.activity, befund.case_count, befund.repetitions, " ".join(befund.cases)]
            for befund in analysis.rework
        ],
    )

    geschrieben["waiting_times"] = _write_csv(
        output_dir / "waiting_times.csv",
        [
            "from_activity",
            "to_activity",
            "observations",
            "evaluated",
            "min_seconds",
            "median_seconds",
            "mean_seconds",
            "max_seconds",
            "threshold_seconds",
            "outliers",
        ],
        [
            [
                stats.transition[0],
                stats.transition[1],
                stats.observations,
                int(stats.evaluated),
                int(stats.minimum),
                int(stats.median),
                round(stats.mean, 1),
                int(stats.maximum),
                int(stats.threshold) if stats.threshold is not None else "",
                stats.outlier_count,
            ]
            for stats in analysis.waiting
        ],
    )

    geschrieben["outliers"] = _write_csv(
        output_dir / "waiting_time_outliers.csv",
        ["from_activity", "to_activity", "case_id", "seconds", "from_line", "to_line"],
        [
            [
                beobachtung.transition[0],
                beobachtung.transition[1],
                beobachtung.case_id,
                int(beobachtung.seconds),
                beobachtung.from_line,
                beobachtung.to_line,
            ]
            for beobachtung in all_outliers(analysis.waiting)
        ],
    )

    geschrieben["rare_paths"] = _write_csv(
        output_dir / "rare_paths.csv",
        ["from_activity", "to_activity", "case_count", "share", "occurrences"],
        [
            [
                pfad.transition[0],
                pfad.transition[1],
                pfad.case_count,
                round(pfad.share, 4),
                pfad.occurrences,
            ]
            for pfad in analysis.rare
        ],
    )

    geschrieben["issues"] = _write_csv(
        output_dir / "validation_issues.csv",
        ["rule", "line_no", "blocking", "description", "message"],
        [
            [
                issue.rule,
                issue.line_no if issue.line_no is not None else "",
                int(issue.is_blocking),
                RULE_DESCRIPTIONS.get(issue.rule, ""),
                issue.message,
            ]
            for issue in ingest.issues
        ],
    )

    return geschrieben


def _write_csv(pfad: Path, kopf: list[str], zeilen: list[list]) -> Path:
    with pfad.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(kopf)
        writer.writerows(zeilen)
    return pfad


def run(
    input_path: str | Path,
    output_dir: str | Path,
    config: AnalysisConfig | None = None,
) -> RunResult:
    """Kompletter Lauf. Wirft bei unbrauchbarem Log oder fehlgeschlagenem Selbsttest."""
    einstellungen = config or AnalysisConfig()
    analysis = analyse(input_path, einstellungen)
    report_text = build_report(analysis)
    dateien = write_outputs(Path(output_dir), analysis, report_text)

    warnungen: list[str] = []
    if einstellungen.graphics:
        bilder, warnungen = write_visuals(
            Path(output_dir), analysis, varianten_anzahl=einstellungen.variant_graphs
        )
        dateien.update(bilder)

    return RunResult(report=report_text, files=dateien, warnings=warnungen)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="process-mining-tool",
        description="Prozessablauf aus einem Event-Log rekonstruieren, Kennzahlen "
        "berechnen und Anomalien markieren.",
    )
    parser.add_argument(
        "input",
        nargs="?",
        default=str(DEFAULT_INPUT),
        help=f"CSV mit den Rollen case_id, activity, timestamp (Default: {DEFAULT_INPUT})",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help=f"Zielordner für den Report (Default: {DEFAULT_OUTPUT_DIR})",
    )

    gruppe_einlesen = parser.add_argument_group("Einlesen")
    gruppe_einlesen.add_argument(
        "--map",
        action="append",
        default=[],
        metavar="ROLLE=SPALTE",
        help='Quellspalte für eine Rolle, z. B. --map activity="concept:name". '
        "Mehrfach angebbar.",
    )
    gruppe_einlesen.add_argument(
        "--mapping-preset",
        choices=sorted(PRESETS),
        help="vorgefertigtes Mapping (xes = case:concept:name / concept:name / time:timestamp)",
    )
    gruppe_einlesen.add_argument(
        "--no-auto-map",
        action="store_true",
        help="keine automatische Spaltenerkennung über Alias-Namen",
    )
    gruppe_einlesen.add_argument(
        "--delimiter", help="CSV-Trennzeichen (Default: aus der Kopfzeile erkannt)"
    )
    gruppe_einlesen.add_argument(
        "--encoding", help="Kodierung der Datei (Default: utf-8, sonst cp1252)"
    )
    gruppe_einlesen.add_argument(
        "--keep-duplicates",
        action="store_true",
        help="exakte Duplikatzeilen als eigenständige Events behalten "
        "(Default: melden und aus der Analyse entfernen)",
    )

    gruppe_analyse = parser.add_argument_group("Analyse")
    gruppe_analyse.add_argument(
        "--top", type=int, default=10, help="Anzahl Übergänge/Varianten im Report (Default: 10)"
    )
    gruppe_analyse.add_argument(
        "--percentile",
        type=float,
        default=DEFAULT_PERCENTILE,
        help=f"Perzentil für Wartezeit-Ausreißer (Default: {DEFAULT_PERCENTILE:g})",
    )
    gruppe_analyse.add_argument(
        "--min-observations",
        type=int,
        default=DEFAULT_MIN_OBSERVATIONS,
        help="Mindestzahl Beobachtungen, ab der eine Kante bewertet wird "
        f"(Default: {DEFAULT_MIN_OBSERVATIONS})",
    )
    gruppe_analyse.add_argument(
        "--rare-threshold",
        type=float,
        default=DEFAULT_RARE_THRESHOLD,
        help="Anteil der Fälle, unter dem eine Kante als seltener Pfad gilt "
        f"(Default: {DEFAULT_RARE_THRESHOLD:g} = 1 %%)",
    )

    gruppe_bilder = parser.add_argument_group("Visueller Report")
    gruppe_bilder.add_argument(
        "--no-graphics",
        action="store_true",
        help="keine Prozesslandkarte und keinen Variantenvergleich erzeugen",
    )
    gruppe_bilder.add_argument(
        "--variant-graphs",
        type=int,
        default=3,
        help="Anzahl Abweichungen neben dem Happy Path (Default: 3)",
    )

    parser.add_argument(
        "-q", "--quiet", action="store_true", help="Report nicht auf der Konsole ausgeben"
    )
    return parser.parse_args(argv)


def config_from_args(args: argparse.Namespace) -> AnalysisConfig:
    """Baut die Konfiguration aus den CLI-Argumenten und prüft sie."""
    mapping: ColumnMapping | None = None
    if args.mapping_preset:
        mapping = ColumnMapping.preset(args.mapping_preset)
    if args.map:
        werte = mapping.as_dict() if mapping else {}
        werte.update(parse_map_arguments(args.map))
        mapping = ColumnMapping.from_dict(werte)

    if args.top < 1:
        raise MappingError("--top muss mindestens 1 sein")
    if not 0.0 <= args.percentile <= 100.0:
        raise MappingError("--percentile muss zwischen 0 und 100 liegen")
    if args.min_observations < 1:
        raise MappingError("--min-observations muss mindestens 1 sein")
    if not 0.0 <= args.rare_threshold <= 1.0:
        raise MappingError("--rare-threshold muss zwischen 0 und 1 liegen")
    if args.variant_graphs < 0:
        raise MappingError("--variant-graphs darf nicht negativ sein")

    return AnalysisConfig(
        top=args.top,
        percentile=args.percentile,
        min_observations=args.min_observations,
        rare_threshold=args.rare_threshold,
        keep_duplicates=args.keep_duplicates,
        mapping=mapping,
        auto_map=not args.no_auto_map,
        delimiter=args.delimiter,
        encoding=args.encoding,
        graphics=not args.no_graphics,
        variant_graphs=args.variant_graphs,
    )


def main(argv: list[str] | None = None) -> int:
    # Umlaute und das Minuszeichen "−" auch in einer cp1252-Konsole ausgeben
    # können. stderr muss mit: dort landen die Fehlermeldungen, die genau diese
    # Zeichen enthalten — ohne das crasht der Fehlerpfad mit UnicodeEncodeError
    # statt die Ursache zu zeigen.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):  # pragma: no cover
            pass

    args = parse_args(argv)
    try:
        config = config_from_args(args)
        ergebnis = run(Path(args.input), Path(args.output_dir), config)
    except MappingError as fehler:
        print(f"FEHLER in der Konfiguration: {fehler}", file=sys.stderr)
        return 3
    except EventLogError as fehler:
        print(f"FEHLER beim Einlesen: {fehler}", file=sys.stderr)
        return 1
    except DfgCompletenessError as fehler:
        print(f"FEHLER im Selbsttest: {fehler}", file=sys.stderr)
        return 2

    if not args.quiet:
        print(ergebnis.report)
    for pfad in ergebnis.files.values():
        print(f"geschrieben: {pfad}")
    for warnung in ergebnis.warnings:
        print(f"WARNUNG: {warnung}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
