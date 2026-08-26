"""Kennzahlen pro Case und über das gesamte Log.

Pro Case: Dauer (letzter − erster Zeitstempel) und Anzahl Events.
Über alle Cases: Min, Max, Median und Durchschnitt für beide Größen.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Mapping, Sequence

from .ingest import Event


def percentile(values: Sequence[float], p: float) -> float | None:
    """Perzentil mit linearer Interpolation zwischen den beiden Nachbarwerten.

    Bewusst selbst gerechnet statt über ``statistics.quantiles``: die Methode ist
    damit festgelegt und von Hand nachrechenbar, was bei den Sollwerten der
    Testdaten den Unterschied zwischen "geprüft" und "geglaubt" ausmacht.

    Rang ``r = (n − 1) · p/100``; liegt r zwischen zwei Werten, wird anteilig
    interpoliert. Für p=90 und n=10 ist r=8,1 — also der neuntgrößte Wert plus
    ein Zehntel des Abstands zum zehntgrößten.
    """
    if not values:
        return None
    if not 0.0 <= p <= 100.0:
        raise ValueError(f"Perzentil muss zwischen 0 und 100 liegen, war {p}")
    daten = sorted(float(wert) for wert in values)
    if len(daten) == 1:
        return daten[0]
    rang = (len(daten) - 1) * (p / 100.0)
    unten = math.floor(rang)
    oben = math.ceil(rang)
    if unten == oben:
        return daten[int(rang)]
    return daten[unten] + (daten[oben] - daten[unten]) * (rang - unten)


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


def format_number(wert: float, stellen: int = 1) -> str:
    """Zahl in deutscher Schreibweise: Punkt als Tausender-, Komma als Dezimaltrenner.

    Liegt hier und nicht im Report, weil Textreport und Weboberfläche dieselben
    Zahlen zeigen müssen — zwei Formatierer wären zwei Gelegenheiten für
    Abweichungen.
    """
    text = f"{wert:,.{stellen}f}"
    return text.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def format_duration(seconds: float) -> str:
    """Sekunden als lesbare Dauer, z. B. ``1d 23h 15m``, ``1m 30s`` oder ``0m``.

    Ein von null verschiedener Sekundenrest wird **immer** ausgegeben, egal wie
    viele Tage, Stunden oder Minuten davorstehen. Die frühere Fassung verschluckte
    ihn, sobald Minuten vorhanden waren: aus 90 s wurde ``1m``. Bei Wartezeiten
    ist das keine Rundung, sondern ein verschwundener Messwert.

    Ausnahme bleibt die Dauer unter einer Minute: dort wäre das führende ``0m``
    nur Ballast, ``45s`` ist die klarere Angabe.
    """
    total = int(round(abs(seconds)))
    vorzeichen = "-" if seconds < 0 else ""
    tage, rest = divmod(total, 86400)
    stunden, rest = divmod(rest, 3600)
    minuten, sekunden = divmod(rest, 60)

    if not tage and not stunden and not minuten and sekunden:
        return f"{vorzeichen}{sekunden}s"

    teile: list[str] = []
    if tage:
        teile.append(f"{tage}d")
    if stunden or tage:
        teile.append(f"{stunden}h")
    teile.append(f"{minuten}m")
    if sekunden:
        teile.append(f"{sekunden}s")
    return vorzeichen + " ".join(teile)
