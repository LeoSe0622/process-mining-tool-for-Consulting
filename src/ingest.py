"""Einlesen und Validierung von Event-Logs (Phase 1).

Erwartete CSV-Struktur mit fester Spaltenstruktur:

    case_id, activity, timestamp

Ein *Event* ist eine einzelne Zeile, ein *Case* die nach ``timestamp``
aufsteigend sortierte Liste aller Events mit derselben ``case_id``.

Validierungsregeln — jede Meldung trägt die physische Zeilennummer der
CSV-Datei, damit ein Befund in der Quelldatei auffindbar ist:

V01  timestamp muss parsebar sein                      -> Zeile ungültig
V02  Timestamps eines Case müssen chronologisch sein   -> Warnung, Zeilen bleiben
V03  case_id und activity dürfen nicht leer sein       -> Zeile ungültig
V04  exakte Duplikatzeilen erkennen und zählen         -> siehe keep_duplicates
V05  Cases mit nur einem Event separat zählen          -> Warnung, Case bleibt

Ungültige Zeilen werden gesammelt und im Report ausgewiesen, nicht
stillschweigend verworfen.
"""

from __future__ import annotations

import csv
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

REQUIRED_COLUMNS: tuple[str, ...] = ("case_id", "activity", "timestamp")

# Bewusst nur eindeutige Formate: US-Datumsangaben wie %m/%d/%Y sind gegenüber
# %d/%m/%Y nicht unterscheidbar und würden Daten still verfälschen. Lieber ein
# sichtbarer V01-Befund als ein falsch interpretierter Zeitstempel.
TIMESTAMP_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%Y/%m/%d %H:%M:%S",
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d.%m.%Y",
)

RULE_DESCRIPTIONS: dict[str, str] = {
    "V01": "Zeitstempel nicht parsebar",
    "V02": "Zeilen eines Case nicht chronologisch (durch Sortierung korrigiert)",
    "V03": "case_id oder activity leer",
    "V04": "exakte Duplikatzeile",
    "V05": "Case mit nur einem Event (liefert keinen Übergang)",
}

# V01/V03 schließen eine Zeile aus der Analyse aus, V02/V04/V05 sind Hinweise
# auf Datenqualität, die den Kennzahlen nicht die Grundlage entziehen.
BLOCKING_RULES: frozenset[str] = frozenset({"V01", "V03"})


class EventLogError(Exception):
    """Die Datei ist als Event-Log unbrauchbar (fehlt, leer, falsche Spalten)."""


@dataclass(frozen=True)
class Event:
    """Ein einzelnes Ereignis aus dem Log."""

    case_id: str
    activity: str
    timestamp: datetime
    line_no: int


@dataclass(frozen=True)
class ValidationIssue:
    """Ein Validierungsbefund; ``line_no`` ist None bei Case-bezogenen Regeln."""

    rule: str
    message: str
    line_no: int | None = None

    def __str__(self) -> str:
        ort = f"Zeile {self.line_no}" if self.line_no is not None else "Case-Ebene"
        return f"[{self.rule}] {ort}: {self.message}"


@dataclass
class IngestResult:
    """Ergebnis des Einlesens: gültige Cases plus vollständiges Fehlerprotokoll."""

    cases: "OrderedDict[str, list[Event]]"
    issues: list[ValidationIssue] = field(default_factory=list)
    source: Path | None = None
    total_rows: int = 0
    invalid_rows: int = 0
    duplicate_rows: int = 0
    duplicates_removed: bool = True
    single_event_cases: list[str] = field(default_factory=list)
    unsorted_cases: list[str] = field(default_factory=list)

    @property
    def valid_events(self) -> int:
        """Anzahl der Events, die tatsächlich in die Analyse eingehen."""
        return sum(len(events) for events in self.cases.values())

    @property
    def case_count(self) -> int:
        return len(self.cases)

    def issues_by_rule(self) -> Counter:
        return Counter(issue.rule for issue in self.issues)

    def issues_for(self, rule: str) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.rule == rule]


def parse_timestamp(raw: str) -> datetime | None:
    """Parst einen Zeitstempel; gibt None zurück, wenn kein Format greift (V01).

    Zeitzonenbehaftete Angaben werden nach UTC umgerechnet und danach als naive
    datetimes geführt, damit ein Log mit gemischten Angaben überhaupt
    vergleichbar und sortierbar bleibt.
    """
    text = (raw or "").strip()
    if not text:
        return None

    iso = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        return _to_naive_utc(datetime.fromisoformat(iso))
    except ValueError:
        pass

    for fmt in TIMESTAMP_FORMATS:
        try:
            return _to_naive_utc(datetime.strptime(text, fmt))
        except ValueError:
            continue
    return None


def _to_naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def load_event_log(path: str | Path, keep_duplicates: bool = False) -> IngestResult:
    """Liest ein Event-Log, validiert es und gruppiert es zu sortierten Cases.

    ``keep_duplicates=True`` behält exakte Duplikatzeilen als eigenständige
    Events; protokolliert werden sie in beiden Fällen als V04.
    """
    source = Path(path)
    if not source.is_file():
        raise EventLogError(f"Event-Log nicht gefunden: {source}")

    issues: list[ValidationIssue] = []
    accepted: list[Event] = []
    seen_rows: dict[tuple[str, str, str], int] = {}
    total_rows = 0
    invalid_rows = 0
    duplicate_rows = 0

    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise EventLogError(f"Event-Log ist leer: {source}")

        header = [(name or "").strip() for name in reader.fieldnames]
        missing = [name for name in REQUIRED_COLUMNS if name not in header]
        if missing:
            raise EventLogError(
                f"Pflichtspalten fehlen in {source}: {', '.join(missing)} "
                f"(gefunden: {', '.join(header)})"
            )

        for row in reader:
            total_rows += 1
            line_no = reader.line_num  # physische Zeilennummer inkl. Kopfzeile
            case_id = (row.get("case_id") or "").strip()
            activity = (row.get("activity") or "").strip()
            raw_timestamp = (row.get("timestamp") or "").strip()

            # --- V03: Pflichtfelder ---------------------------------------
            leer = [
                name
                for name, value in (("case_id", case_id), ("activity", activity))
                if not value
            ]
            if leer:
                issues.append(
                    ValidationIssue(
                        "V03",
                        f"{' und '.join(leer)} ist leer — Zeile wird nicht ausgewertet",
                        line_no,
                    )
                )
                invalid_rows += 1
                continue

            # --- V01: Zeitstempel -----------------------------------------
            timestamp = parse_timestamp(raw_timestamp)
            if timestamp is None:
                issues.append(
                    ValidationIssue(
                        "V01",
                        f"Zeitstempel {raw_timestamp!r} nicht parsebar "
                        f"(Case {case_id!r}, Aktivität {activity!r}) — "
                        f"Zeile wird nicht ausgewertet",
                        line_no,
                    )
                )
                invalid_rows += 1
                continue

            # --- V04: exakte Duplikate ------------------------------------
            key = (case_id, activity, raw_timestamp)
            if key in seen_rows:
                duplicate_rows += 1
                verbleib = (
                    "beibehalten" if keep_duplicates else "aus der Analyse entfernt"
                )
                issues.append(
                    ValidationIssue(
                        "V04",
                        f"exakte Duplikatzeile zu Zeile {seen_rows[key]} "
                        f"({case_id} / {activity} / {raw_timestamp}) — {verbleib}",
                        line_no,
                    )
                )
                if not keep_duplicates:
                    continue
            else:
                seen_rows[key] = line_no

            accepted.append(Event(case_id, activity, timestamp, line_no))

    cases, unsorted_cases, sort_issues = _group_into_cases(accepted)
    issues.extend(sort_issues)

    # --- V05: Cases ohne jeden Übergang -------------------------------
    single_event_cases = [cid for cid, events in cases.items() if len(events) == 1]
    for case_id in single_event_cases:
        zeile = cases[case_id][0].line_no
        issues.append(
            ValidationIssue(
                "V05",
                f"Case {case_id!r} enthält nur ein Event (Zeile {zeile}) und liefert "
                f"daher keinen Übergang für den DFG",
            )
        )

    issues.sort(key=lambda issue: (issue.rule, issue.line_no or 0))

    return IngestResult(
        cases=cases,
        issues=issues,
        source=source,
        total_rows=total_rows,
        invalid_rows=invalid_rows,
        duplicate_rows=duplicate_rows,
        duplicates_removed=not keep_duplicates,
        single_event_cases=single_event_cases,
        unsorted_cases=unsorted_cases,
    )


def _group_into_cases(
    events: list[Event],
) -> tuple["OrderedDict[str, list[Event]]", list[str], list[ValidationIssue]]:
    """Gruppiert Events zu Cases und sortiert jeden Case nach Zeitstempel (V02).

    Sortiert wird nach ``(timestamp, line_no)``: bei identischem Zeitstempel
    entscheidet die Reihenfolge in der Datei, damit das Ergebnis reproduzierbar
    ist und nicht von der Eingabereihenfolge abhängt.
    """
    grouped: "OrderedDict[str, list[Event]]" = OrderedDict()
    for event in events:
        grouped.setdefault(event.case_id, []).append(event)

    unsorted_cases: list[str] = []
    issues: list[ValidationIssue] = []

    for case_id, case_events in grouped.items():
        vorher = [event.line_no for event in case_events]
        case_events.sort(key=lambda event: (event.timestamp, event.line_no))
        nachher = [event.line_no for event in case_events]

        if vorher != nachher:
            unsorted_cases.append(case_id)
            issues.append(
                ValidationIssue(
                    "V02",
                    f"Case {case_id!r}: Zeilen stehen in der Datei nicht "
                    f"chronologisch (Dateireihenfolge {vorher} -> chronologisch "
                    f"{nachher}); durch Sortierung korrigiert",
                )
            )

        # Nicht vorausgesetzt, sondern geprüft: nach dem Sortieren muss die Kette
        # monoton steigend sein. Schlägt das fehl, ist der Sortierschlüssel
        # kaputt (z. B. nicht vergleichbare Zeitstempel) — dann darf hier kein
        # stillschweigend falscher DFG entstehen.
        for links, rechts in zip(case_events, case_events[1:]):
            if rechts.timestamp < links.timestamp:
                raise EventLogError(
                    f"V02 verletzt: Case {case_id!r} ist nach der Sortierung nicht "
                    f"chronologisch (Zeile {links.line_no}: {links.timestamp} > "
                    f"Zeile {rechts.line_no}: {rechts.timestamp})"
                )

    return grouped, unsorted_cases, issues
