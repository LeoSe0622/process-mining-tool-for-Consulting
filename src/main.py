"""Orchestrierung und CLI-Einstieg für Phase 1.

Ablauf: Event-Log einlesen und validieren -> Directly-Follows-Graph bauen ->
Selbsttest -> Kennzahlen rechnen -> Report nach ``output/`` schreiben.

Aufruf:

    python -m src.main                          # nutzt tests/testdaten.csv
    python -m src.main data/mein_log.csv
    python -m src.main data/mein_log.csv --keep-duplicates --top 20
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):  # erlaubt auch "python src/main.py"
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.discovery import (
    DfgCompletenessError,
    activities,
    build_dfg,
    end_activities,
    start_activities,
    top_transitions,
    verify_dfg,
)
from src.ingest import RULE_DESCRIPTIONS, EventLogError, IngestResult, load_event_log
from src.metrics import LogMetrics, Summary, compute_metrics, format_duration

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = PROJECT_ROOT / "tests" / "testdaten.csv"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output"
LINIE = "=" * 78
DUENN = "-" * 78


def build_report(
    ingest: IngestResult,
    dfg,
    check,
    metrics: LogMetrics,
    top: int = 10,
    created_at: datetime | None = None,
) -> str:
    """Baut den Textreport als String (damit er auch testbar ist)."""
    zeitpunkt = created_at or datetime.now()
    zeilen: list[str] = [
        LINIE,
        "PROCESS MINING — PHASE 1: PROZESSREKONSTRUKTION UND KENNZAHLEN",
        LINIE,
        f"Quelldatei      : {ingest.source}",
        f"Erstellt        : {zeitpunkt:%Y-%m-%d %H:%M:%S}",
        f"Duplikatzeilen  : {'aus der Analyse entfernt' if ingest.duplicates_removed else 'beibehalten'}",
        "",
        "1. MENGENGERÜST",
        DUENN,
        f"  gelesene Datenzeilen           : {ingest.total_rows}",
        f"  davon ungültig (V01, V03)      : {ingest.invalid_rows}",
        f"  davon exakte Duplikate (V04)   : {ingest.duplicate_rows}",
        f"  gültige Events in der Analyse  : {ingest.valid_events}",
        f"  Cases                          : {ingest.case_count}",
        f"  Cases mit nur 1 Event (V05)    : {len(ingest.single_event_cases)}",
        f"  verschiedene Aktivitäten       : {len(activities(ingest.cases))}",
        "",
        "2. DFG-SELBSTTEST (Vollständigkeitsbeweis)",
        DUENN,
        "  Ein Case mit n Events hat genau n−1 Übergänge. Über alle Cases muss",
        "  die Summe der Kantenhäufigkeiten deshalb exakt aufgehen:",
        "",
        f"    {check.formula}",
        "",
        f"  Ergebnis: {'BESTANDEN' if check.ok else 'FEHLGESCHLAGEN'}",
        "",
        f"3. TOP-{top} ÜBERGÄNGE (Directly-Follows-Graph)",
        DUENN,
    ]

    if dfg:
        rang_breite = 4
        paare = top_transitions(dfg, top)
        breite = max((len(f"{a} → {b}") for (a, b), _ in paare), default=20)
        zeilen.append(f"  {'#':<{rang_breite}}{'Übergang':<{breite}}  {'Anzahl':>7}  {'Anteil':>7}")
        summe = sum(dfg.values())
        for rang, ((a, b), anzahl) in enumerate(paare, start=1):
            anteil = anzahl / summe * 100 if summe else 0.0
            zeilen.append(
                f"  {rang:<{rang_breite}}{a + ' → ' + b:<{breite}}  {anzahl:>7}  "
                f"{_zahl(anteil) + '%':>7}"
            )
        zeilen.append("")
        zeilen.append(f"  verschiedene Kanten: {len(dfg)} | Summe aller Häufigkeiten: {summe}")
    else:
        zeilen.append("  (keine Übergänge — kein Case mit mehr als einem Event)")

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
    zeilen += _verteilungs_block(metrics.duration_seconds, metrics.event_count)

    zeilen += ["", "6. CASES IM DETAIL", DUENN]
    if metrics.cases:
        id_breite = max(max(len(c.case_id) for c in metrics.cases), len("Case"))
        zeilen.append(
            f"  {'Case':<{id_breite}}  {'Events':>6}  {'Start':<19}  {'Ende':<19}  Dauer"
        )
        for case in sorted(metrics.cases, key=lambda c: c.duration_seconds, reverse=True):
            zeilen.append(
                f"  {case.case_id:<{id_breite}}  {case.event_count:>6}  "
                f"{case.first_timestamp:%Y-%m-%d %H:%M:%S}  "
                f"{case.last_timestamp:%Y-%m-%d %H:%M:%S}  "
                f"{format_duration(case.duration_seconds)}"
            )
    else:
        zeilen.append("  (keine gültigen Cases)")

    zeilen += ["", "7. VALIDIERUNGSBEFUNDE", DUENN]
    nach_regel = ingest.issues_by_rule()
    if nach_regel:
        for regel in sorted(RULE_DESCRIPTIONS):
            zeilen.append(
                f"  {regel:>6}  {nach_regel.get(regel, 0):>3}  {RULE_DESCRIPTIONS[regel]}"
            )
        zeilen.append(f"  {'gesamt':>6}  {len(ingest.issues):>3}")
        zeilen.append("")
        zeilen.append("  Einzelbefunde:")
        for issue in ingest.issues:
            zeilen.append(f"    {issue}")
    else:
        zeilen.append("  keine Befunde — das Log ist sauber")

    zeilen += ["", LINIE, "Ende des Reports", LINIE, ""]
    return "\n".join(zeilen)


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


def write_outputs(
    output_dir: Path,
    report_text: str,
    dfg,
    metrics: LogMetrics,
    ingest: IngestResult,
) -> dict[str, Path]:
    """Schreibt Textreport und die begleitenden CSV-Dateien nach ``output/``."""
    output_dir.mkdir(parents=True, exist_ok=True)

    report_path = output_dir / "report.txt"
    report_path.write_text(report_text, encoding="utf-8")

    transitions_path = output_dir / "transitions.csv"
    with transitions_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["from_activity", "to_activity", "count"])
        for (a, b), anzahl in top_transitions(dfg, limit=len(dfg)):
            writer.writerow([a, b, anzahl])

    cases_path = output_dir / "cases.csv"
    with cases_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["case_id", "event_count", "first_timestamp", "last_timestamp", "duration_seconds"]
        )
        for case in metrics.cases:
            writer.writerow(
                [
                    case.case_id,
                    case.event_count,
                    case.first_timestamp.isoformat(sep=" "),
                    case.last_timestamp.isoformat(sep=" "),
                    int(case.duration_seconds),
                ]
            )

    issues_path = output_dir / "validation_issues.csv"
    with issues_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["rule", "line_no", "description", "message"])
        for issue in ingest.issues:
            writer.writerow(
                [
                    issue.rule,
                    issue.line_no if issue.line_no is not None else "",
                    RULE_DESCRIPTIONS.get(issue.rule, ""),
                    issue.message,
                ]
            )

    return {
        "report": report_path,
        "transitions": transitions_path,
        "cases": cases_path,
        "issues": issues_path,
    }


def run(
    input_path: Path,
    output_dir: Path,
    keep_duplicates: bool = False,
    top: int = 10,
) -> tuple[str, dict[str, Path]]:
    """Kompletter Phase-1-Lauf. Wirft bei unbrauchbarem Log oder fehlgeschlagenem Selbsttest."""
    ingest = load_event_log(input_path, keep_duplicates=keep_duplicates)
    dfg = build_dfg(ingest.cases)
    check = verify_dfg(dfg, ingest.cases)  # harter Vollständigkeitscheck
    metrics = compute_metrics(ingest.cases)
    report_text = build_report(ingest, dfg, check, metrics, top=top)
    geschrieben = write_outputs(output_dir, report_text, dfg, metrics, ingest)
    return report_text, geschrieben


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="process-mining-tool",
        description="Phase 1: Prozessablauf aus einem Event-Log rekonstruieren "
        "und Grundkennzahlen berechnen.",
    )
    parser.add_argument(
        "input",
        nargs="?",
        default=str(DEFAULT_INPUT),
        help=f"CSV mit den Spalten case_id, activity, timestamp (Default: {DEFAULT_INPUT})",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help=f"Zielordner für den Report (Default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--keep-duplicates",
        action="store_true",
        help="exakte Duplikatzeilen als eigenständige Events behalten "
        "(Default: melden und aus der Analyse entfernen)",
    )
    parser.add_argument(
        "--top", type=int, default=10, help="Anzahl der Übergänge im Report (Default: 10)"
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="Report nicht auf der Konsole ausgeben"
    )
    return parser.parse_args(argv)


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
        report_text, geschrieben = run(
            Path(args.input),
            Path(args.output_dir),
            keep_duplicates=args.keep_duplicates,
            top=args.top,
        )
    except EventLogError as fehler:
        print(f"FEHLER beim Einlesen: {fehler}", file=sys.stderr)
        return 1
    except DfgCompletenessError as fehler:
        print(f"FEHLER im DFG-Selbsttest: {fehler}", file=sys.stderr)
        return 2

    if not args.quiet:
        print(report_text)
    for name, pfad in geschrieben.items():
        print(f"geschrieben: {pfad}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
