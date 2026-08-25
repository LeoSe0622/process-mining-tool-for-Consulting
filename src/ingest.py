"""Einlesen und Validierung von Event-Logs.

Erwartet wird eine CSV mit drei Rollen — ``case_id``, ``activity``, ``timestamp``.
Wie die Spalten in der Quelldatei *heißen*, ist ab Phase 2 konfigurierbar; die
Übersetzung erledigt :mod:`src.mapping`.

Ein *Event* ist eine einzelne Zeile, ein *Case* die nach ``timestamp``
aufsteigend sortierte Liste aller Events mit derselben ``case_id``.

Validierungsregeln — jede Meldung trägt die physische Zeilennummer der
CSV-Datei, damit ein Befund in der Quelldatei auffindbar ist:

V01  timestamp muss parsebar sein                      -> Zeile ungültig
V02  Timestamps eines Case müssen chronologisch sein   -> Warnung, Zeilen bleiben
V03  case_id und activity dürfen nicht leer sein       -> Zeile ungültig
V04  exakte Duplikatzeilen erkennen und zählen         -> siehe keep_duplicates
V05  Cases mit nur einem Event separat zählen          -> Warnung, Case bleibt
V06  Zeile muss die erwartete Spaltenanzahl haben      -> Zeile ungültig
V07  Aktivitätsnamen, die nur in Schreibweise abweichen-> Warnung, keine Änderung
V08  gleiche Zeitstempel innerhalb eines Case          -> Warnung, Reihenfolge unbelegt

Ungültige Zeilen werden gesammelt und im Report ausgewiesen, nicht
stillschweigend verworfen.
"""

from __future__ import annotations

import csv
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .mapping import ColumnMapping, MappingError, resolve_mapping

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
    "V06": "Zeile hat nicht die erwartete Spaltenanzahl",
    "V07": "Aktivitätsnamen unterscheiden sich nur in der Schreibweise",
    "V08": "mehrere Events eines Case mit identischem Zeitstempel",
}

# V01, V03 und V06 machen eine Zeile unbrauchbar — sie fällt aus der Analyse.
# V02, V04, V05, V07 und V08 sind Qualitätshinweise, die den Kennzahlen nicht
# die Grundlage entziehen.
BLOCKING_RULES: frozenset[str] = frozenset({"V01", "V03", "V06"})

# Kandidaten für die Trennzeichenerkennung, in Prüfreihenfolge.
DELIMITER_CANDIDATES: tuple[str, ...] = (",", ";", "\t", "|")
ENCODING_CANDIDATES: tuple[str, ...] = ("utf-8-sig", "cp1252")

_RESTKEY = "__ueberzaehlige_felder__"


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
    """Ein Validierungsbefund; ``line_no`` ist None bei Case- oder Logebene."""

    rule: str
    message: str
    line_no: int | None = None

    @property
    def is_blocking(self) -> bool:
        """True, wenn die betroffene Zeile aus der Analyse fällt."""
        return self.rule in BLOCKING_RULES

    def __str__(self) -> str:
        ort = f"Zeile {self.line_no}" if self.line_no is not None else "Case-Ebene"
        return f"[{self.rule}] {ort}: {self.message}"


@dataclass
class IngestResult:
    """Ergebnis des Einlesens: gültige Cases plus vollständiges Fehlerprotokoll."""

    cases: "OrderedDict[str, list[Event]]"
    issues: list[ValidationIssue] = field(default_factory=list)
    source: Path | None = None
    mapping: ColumnMapping = field(default_factory=ColumnMapping)
    mapping_notes: list[str] = field(default_factory=list)
    delimiter: str = ","
    encoding: str = "utf-8-sig"
    total_rows: int = 0
    invalid_rows: int = 0
    duplicate_rows: int = 0
    duplicates_removed: bool = True
    single_event_cases: list[str] = field(default_factory=list)
    unsorted_cases: list[str] = field(default_factory=list)
    tied_timestamp_cases: list[str] = field(default_factory=list)
    spelling_groups: list[tuple[str, ...]] = field(default_factory=list)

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


def normalize_activity(activity: str) -> str:
    """Vergleichsform eines Aktivitätsnamens für V07 (klein, Leerraum vereinheitlicht)."""
    return " ".join((activity or "").casefold().split())


def sniff_delimiter(header_line: str) -> str:
    """Rät das Trennzeichen anhand der Kopfzeile.

    Bewusst simpel und deterministisch: gezählt wird, welcher Kandidat in der
    Kopfzeile am häufigsten vorkommt. ``csv.Sniffer`` ist bei kurzen oder
    ungewöhnlichen Kopfzeilen unzuverlässig, und ein falsch geratenes
    Trennzeichen ist ein Fehler, der sich durch die ganze Auswertung zieht.
    """
    treffer = {kandidat: header_line.count(kandidat) for kandidat in DELIMITER_CANDIDATES}
    bester = max(treffer, key=lambda kandidat: treffer[kandidat])
    return bester if treffer[bester] > 0 else ","


def _open_text(source: Path, encoding: str | None):
    """Öffnet die Datei und ermittelt dabei die Kodierung (UTF-8, sonst cp1252)."""
    kandidaten = (encoding,) if encoding else ENCODING_CANDIDATES
    letzter_fehler: UnicodeDecodeError | None = None
    for kodierung in kandidaten:
        handle = source.open("r", encoding=kodierung, newline="")
        try:
            handle.read(8192)
            handle.seek(0)
            return handle, kodierung
        except UnicodeDecodeError as fehler:
            handle.close()
            letzter_fehler = fehler
    raise EventLogError(
        f"{source} lässt sich weder als {' noch als '.join(ENCODING_CANDIDATES)} lesen "
        f"({letzter_fehler}). Bitte die Kodierung mit --encoding angeben."
    )


def load_event_log(
    path: str | Path,
    keep_duplicates: bool = False,
    mapping: ColumnMapping | None = None,
    auto_map: bool = True,
    delimiter: str | None = None,
    encoding: str | None = None,
) -> IngestResult:
    """Liest ein Event-Log, validiert es und gruppiert es zu sortierten Cases.

    ``mapping`` gibt die Quellspalten vor; ohne Angabe werden erst die
    Standardnamen und dann bekannte Alias-Namen probiert (``auto_map``).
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

    handle, kodierung = _open_text(source, encoding)
    with handle:
        kopfzeile = handle.readline()
        handle.seek(0)
        if not kopfzeile.strip():
            raise EventLogError(f"Event-Log ist leer: {source}")

        trennzeichen = delimiter or sniff_delimiter(kopfzeile)
        reader = csv.DictReader(
            handle, delimiter=trennzeichen, restkey=_RESTKEY, restval=None
        )
        if reader.fieldnames is None:
            raise EventLogError(f"Event-Log ist leer: {source}")

        header = [(name or "").strip() for name in reader.fieldnames]
        reader.fieldnames = header
        try:
            aktives_mapping, mapping_notes = resolve_mapping(header, mapping, auto=auto_map)
        except MappingError as fehler:
            raise EventLogError(str(fehler)) from None

        fehlend = [
            spalte for spalte in aktives_mapping.source_columns if spalte not in header
        ]
        if fehlend:
            raise EventLogError(
                f"Pflichtspalten fehlen in {source}: {', '.join(fehlend)} "
                f"(gefunden: {', '.join(header)})"
            )

        spalte_case = aktives_mapping.case_id
        spalte_activity = aktives_mapping.activity
        spalte_timestamp = aktives_mapping.timestamp

        try:
            zeilen = [(reader.line_num, row) for row in reader]
        except UnicodeDecodeError as fehler:  # pragma: no cover - abhängig von der Datei
            raise EventLogError(
                f"{source} ist nicht durchgehend als {kodierung} lesbar ({fehler}). "
                f"Bitte die Kodierung mit --encoding angeben."
            ) from None

        for line_no, row in zeilen:
            total_rows += 1

            # --- V06: Spaltenanzahl ---------------------------------------
            ueberzaehlig = row.get(_RESTKEY) or []
            fehlende_felder = [name for name in header if row.get(name) is None]
            if ueberzaehlig or fehlende_felder:
                gezaehlt = len(header) - len(fehlende_felder) + len(ueberzaehlig)
                grund = (
                    f"{gezaehlt} Felder statt {len(header)} — "
                    + ("überzählige Felder: " + ", ".join(map(repr, ueberzaehlig))
                       if ueberzaehlig
                       else "fehlende Spalten: " + ", ".join(fehlende_felder))
                )
                issues.append(
                    ValidationIssue(
                        "V06", f"{grund} — Zeile wird nicht ausgewertet", line_no
                    )
                )
                invalid_rows += 1
                continue

            case_id = (row.get(spalte_case) or "").strip()
            activity = (row.get(spalte_activity) or "").strip()
            raw_timestamp = (row.get(spalte_timestamp) or "").strip()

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

    # --- V07: uneinheitliche Schreibweisen ----------------------------
    spelling_groups, spelling_issues = _check_activity_spellings(cases)
    issues.extend(spelling_issues)

    # --- V08: gleiche Zeitstempel innerhalb eines Case ----------------
    tied_cases, tie_issues = _check_timestamp_ties(cases)
    issues.extend(tie_issues)

    issues.sort(key=lambda issue: (issue.rule, issue.line_no or 0))

    return IngestResult(
        cases=cases,
        issues=issues,
        source=source,
        mapping=aktives_mapping,
        mapping_notes=mapping_notes,
        delimiter=trennzeichen,
        encoding=kodierung,
        total_rows=total_rows,
        invalid_rows=invalid_rows,
        duplicate_rows=duplicate_rows,
        duplicates_removed=not keep_duplicates,
        single_event_cases=single_event_cases,
        unsorted_cases=unsorted_cases,
        tied_timestamp_cases=tied_cases,
        spelling_groups=spelling_groups,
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


def _check_activity_spellings(
    cases: "OrderedDict[str, list[Event]]",
) -> tuple[list[tuple[str, ...]], list[ValidationIssue]]:
    """V07: Aktivitätsnamen, die sich nur in Groß-/Kleinschreibung oder Leerraum unterscheiden.

    Solche Namen werden im DFG zu getrennten Knoten für denselben Prozessschritt —
    der Graph zeigt dann eine Verzweigung, die es nie gab. Zusammengeführt wird
    hier bewusst *nicht*: ob zwei Schreibweisen wirklich dasselbe meinen, ist eine
    fachliche Entscheidung, keine technische.
    """
    haeufigkeit: Counter = Counter()
    for events in cases.values():
        haeufigkeit.update(event.activity for event in events)

    nach_normalform: dict[str, set[str]] = defaultdict(set)
    for name in haeufigkeit:
        nach_normalform[normalize_activity(name)].add(name)

    gruppen: list[tuple[str, ...]] = []
    issues: list[ValidationIssue] = []
    for normalform in sorted(nach_normalform):
        schreibweisen = nach_normalform[normalform]
        if len(schreibweisen) < 2:
            continue
        sortiert = tuple(sorted(schreibweisen))
        gruppen.append(sortiert)
        aufzaehlung = ", ".join(f"{name!r} ({haeufigkeit[name]}x)" for name in sortiert)
        issues.append(
            ValidationIssue(
                "V07",
                f"{len(sortiert)} Schreibweisen derselben Aktivität: {aufzaehlung} — "
                f"sie erscheinen im Prozessbild als getrennte Schritte; "
                f"Zusammenführung ist eine fachliche Entscheidung und erfolgt nicht automatisch",
            )
        )
    return gruppen, issues


def _check_timestamp_ties(
    cases: "OrderedDict[str, list[Event]]",
) -> tuple[list[str], list[ValidationIssue]]:
    """V08: mehrere Events eines Case tragen denselben Zeitstempel.

    Dann ist ihre Reihenfolge nicht durch die Daten belegt, sondern stammt aus
    der Dateireihenfolge. Der DFG bleibt rechnerisch vollständig, aber die
    betroffenen Kanten sind eine Annahme — und das muss im Report stehen.
    """
    betroffen: list[str] = []
    issues: list[ValidationIssue] = []

    for case_id, events in cases.items():
        gruppen: dict[datetime, list[int]] = defaultdict(list)
        for event in events:
            gruppen[event.timestamp].append(event.line_no)
        kollisionen = {ts: zeilen for ts, zeilen in gruppen.items() if len(zeilen) > 1}
        if not kollisionen:
            continue
        betroffen.append(case_id)
        beschreibung = "; ".join(
            f"{ts:%Y-%m-%d %H:%M:%S} in den Zeilen {zeilen}"
            for ts, zeilen in sorted(kollisionen.items())
        )
        issues.append(
            ValidationIssue(
                "V08",
                f"Case {case_id!r}: identische Zeitstempel ({beschreibung}) — "
                f"die Reihenfolge dieser Events stammt aus der Dateireihenfolge, "
                f"nicht aus den Daten",
            )
        )
    return betroffen, issues
