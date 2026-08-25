"""Kennzahlen pro Case und über das gesamte Log.

Pro Case: Dauer (letzter − erster Zeitstempel) und Anzahl Events.
Über alle Cases: Min, Max, Median und Durchschnitt für beide Größen.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Mapping, Sequence

from .ingest import Event


@dataclass(frozen=True)
class CaseMetrics:
    """Kennzahlen eines einzelnen Case."""

    case_id: str
    event_count: int
    first_timestamp: datetime
    last_timestamp: datetime

    @property
    def duration(self) -> timedelta:
        return self.last_timestamp - self.first_timestamp

    @property
    def duration_seconds(self) -> float:
        return self.duration.total_seconds()


@dataclass(frozen=True)
class Summary:
    """Verteilung einer Kennzahl über alle Cases."""

    count: int
    minimum: float
    maximum: float
    median: float
    mean: float


@dataclass(frozen=True)
class LogMetrics:
    """Alle Kennzahlen eines Logs auf einen Blick."""

    cases: list[CaseMetrics]
    duration_seconds: Summary | None
    event_count: Summary | None

    @property
    def case_count(self) -> int:
        return len(self.cases)

    @property
    def total_events(self) -> int:
        return sum(case.event_count for case in self.cases)


def summarize(values: Sequence[float]) -> Summary | None:
    """Min/Max/Median/Durchschnitt; None bei leerer Eingabe.

    ``statistics.median`` mittelt bei gerader Anzahl die beiden mittleren Werte
    (Standarddefinition), statt willkürlich einen der beiden zu wählen.
    """
    if not values:
        return None
    return Summary(
        count=len(values),
        minimum=float(min(values)),
        maximum=float(max(values)),
        median=float(statistics.median(values)),
        mean=float(statistics.fmean(values)),
    )


def case_metrics(cases: Mapping[str, Sequence[Event]]) -> list[CaseMetrics]:
    """Kennzahlen je Case. Erwartet chronologisch sortierte Events (siehe ingest)."""
    ergebnis: list[CaseMetrics] = []
    for case_id, events in cases.items():
        if not events:
            continue
        ergebnis.append(
            CaseMetrics(
                case_id=case_id,
                event_count=len(events),
                first_timestamp=events[0].timestamp,
                last_timestamp=events[-1].timestamp,
            )
        )
    return ergebnis


def compute_metrics(cases: Mapping[str, Sequence[Event]]) -> LogMetrics:
    """Baut aus den Cases die vollständigen Kennzahlen des Logs."""
    einzeln = case_metrics(cases)
    return LogMetrics(
        cases=einzeln,
        duration_seconds=summarize([case.duration_seconds for case in einzeln]),
        event_count=summarize([case.event_count for case in einzeln]),
    )


def format_duration(seconds: float) -> str:
    """Sekunden als lesbare Dauer, z. B. ``1d 23h 15m`` oder ``0m``."""
    total = int(round(abs(seconds)))
    vorzeichen = "-" if seconds < 0 else ""
    tage, rest = divmod(total, 86400)
    stunden, rest = divmod(rest, 3600)
    minuten, sekunden = divmod(rest, 60)

    teile: list[str] = []
    if tage:
        teile.append(f"{tage}d")
    if stunden or tage:
        teile.append(f"{stunden}h")
    teile.append(f"{minuten}m")
    if not tage and not stunden and sekunden and not minuten:
        teile = [f"{sekunden}s"]
    return vorzeichen + " ".join(teile)
