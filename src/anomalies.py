"""Anomalie-Erkennung: Rework, Wartezeit-Ausreißer und seltene Pfade.

Drei Regeln, die aus dem rekonstruierten Prozess die Stellen herausziehen, die
in einer Diagnose erklärungsbedürftig sind:

* **Rework** — dieselbe Aktivität taucht in einem Fall mehrfach auf, ohne direkt
  hintereinander zu stehen. Das ist eine Schleife: der Fall war schon weiter und
  ist zurückgefallen.
* **Wartezeit-Ausreißer** — pro Kante die Verteilung der Zeitdifferenzen bilden
  und alles über dem 90. Perzentil markieren. Bewusst das Perzentil und nicht der
  Durchschnitt: ein einzelner Extremfall verzieht den Durchschnitt so weit, dass
  er hinterher niemanden mehr als Ausreißer erkennt.
* **Seltene Pfade** — Kanten, die nur in einem sehr kleinen Teil der Fälle
  vorkommen, sind Abweichungen vom Standardprozess.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Mapping, Sequence

from .discovery import Transition, activity_sequence
from .ingest import Event
from .metrics import percentile

# Voreinstellungen; über die CLI überschreibbar.
DEFAULT_PERCENTILE = 90.0
DEFAULT_MIN_OBSERVATIONS = 5
DEFAULT_RARE_THRESHOLD = 0.01


# --------------------------------------------------------------------------
# Rework
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ReworkFinding:
    """Wie oft eine Aktivität als Schleife wieder aufgegriffen wurde."""

    activity: str
    cases: tuple[str, ...]
    repetitions: int

    @property
    def case_count(self) -> int:
        return len(self.cases)


def collapse_repeats(folge: Sequence[str]) -> list[str]:
    """Fasst direkt aufeinanderfolgende Wiederholungen zu einem Vorkommen zusammen.

    ``A, P, P, G`` wird zu ``A, P, G``. Danach ist "kommt mehrfach vor" gleich-
    bedeutend mit "kommt mehrfach *nicht direkt hintereinander* vor" — genau die
    Definition von Rework. Eine doppelt erfasste Zeile oder ein Statuswechsel
    ohne Zwischenschritt ist eben keine Schleife.
    """
    zusammengefasst: list[str] = []
    for aktivitaet in folge:
        if not zusammengefasst or zusammengefasst[-1] != aktivitaet:
            zusammengefasst.append(aktivitaet)
    return zusammengefasst


def rework_in_case(events: Sequence[Event]) -> dict[str, int]:
    """Rework-Wiederholungen eines einzelnen Case, je Aktivität."""
    zusammengefasst = collapse_repeats(activity_sequence(events))
    haeufigkeit = Counter(zusammengefasst)
    return {name: anzahl - 1 for name, anzahl in haeufigkeit.items() if anzahl > 1}


def find_rework(cases: Mapping[str, Sequence[Event]]) -> list[ReworkFinding]:
    """Rework je Aktivität über alle Fälle, absteigend nach betroffenen Fällen."""
    faelle: dict[str, list[str]] = defaultdict(list)
    wiederholungen: Counter = Counter()

    for case_id, events in cases.items():
        for aktivitaet, anzahl in rework_in_case(events).items():
            faelle[aktivitaet].append(case_id)
            wiederholungen[aktivitaet] += anzahl

    befunde = [
        ReworkFinding(
            activity=aktivitaet,
            cases=tuple(betroffene),
            repetitions=wiederholungen[aktivitaet],
        )
        for aktivitaet, betroffene in faelle.items()
    ]
    return sorted(befunde, key=lambda b: (-b.case_count, -b.repetitions, b.activity))


# --------------------------------------------------------------------------
# Wartezeit-Ausreißer
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class WaitingTime:
    """Eine einzelne beobachtete Wartezeit auf einer Kante."""

    transition: Transition
    case_id: str
    seconds: float
    from_line: int
    to_line: int


@dataclass(frozen=True)
class TransitionWaitingStats:
    """Verteilung der Wartezeiten einer Kante plus die Ausreißer darüber."""

    transition: Transition
    observations: int
    minimum: float
    median: float
    mean: float
    maximum: float
    threshold: float | None
    outliers: tuple[WaitingTime, ...]
    evaluated: bool
    percentile_used: float

    @property
    def outlier_count(self) -> int:
        return len(self.outliers)


def waiting_times(cases: Mapping[str, Sequence[Event]]) -> dict[Transition, list[WaitingTime]]:
    """Sammelt für jede Kante alle beobachteten Zeitdifferenzen."""
    gesammelt: dict[Transition, list[WaitingTime]] = defaultdict(list)
    for case_id, events in cases.items():
        for links, rechts in zip(events, events[1:]):
            kante = (links.activity, rechts.activity)
            gesammelt[kante].append(
                WaitingTime(
                    transition=kante,
                    case_id=case_id,
                    seconds=(rechts.timestamp - links.timestamp).total_seconds(),
                    from_line=links.line_no,
                    to_line=rechts.line_no,
                )
            )
    return dict(gesammelt)


def all_waiting_seconds(cases: Mapping[str, Sequence[Event]]) -> list[float]:
    """Alle Wartezeiten des Logs in einem Topf, über alle Kanten hinweg."""
    return [
        beobachtung.seconds
        for beobachtungen in waiting_times(cases).values()
        for beobachtung in beobachtungen
    ]


def overall_waiting_median(cases: Mapping[str, Sequence[Event]]) -> float | None:
    """Median aller Wartezeiten des Logs — die Bezugsgröße der Ampel.

    Bewusst der *globale* Median und nicht der je Kante: die Prozesslandkarte soll
    zeigen, wo der Prozess insgesamt steht. Jede Kante gegen ihre eigene Verteilung
    zu färben, machte fast alles grün — jede Kante ist für sich genommen normal —
    und der Engpass würde unsichtbar.
    """
    return percentile(all_waiting_seconds(cases), 50.0)


def find_waiting_time_outliers(
    cases: Mapping[str, Sequence[Event]],
    p: float = DEFAULT_PERCENTILE,
    min_observations: int = DEFAULT_MIN_OBSERVATIONS,
) -> list[TransitionWaitingStats]:
    """Wartezeit-Statistik je Kante; Ausreißer sind Werte **über** dem Perzentil.

    ``min_observations`` ist die Untergrenze, ab der ein Perzentil überhaupt eine
    Aussage trägt. Bei drei Beobachtungen ist das 90. Perzentil praktisch das
    Maximum — man würde per Konstruktion immer den größten Wert "finden" und
    hätte damit keine Anomalie, sondern eine Tautologie gemessen. Kanten unter
    der Grenze werden deshalb ausgewiesen, aber nicht bewertet.
    """
    ergebnis: list[TransitionWaitingStats] = []

    for kante, beobachtungen in waiting_times(cases).items():
        werte = [beobachtung.seconds for beobachtung in beobachtungen]
        sortiert = sorted(werte)
        bewertbar = len(werte) >= min_observations
        schwelle = percentile(werte, p) if bewertbar else None

        ausreisser: tuple[WaitingTime, ...] = ()
        if schwelle is not None:
            ausreisser = tuple(
                sorted(
                    (b for b in beobachtungen if b.seconds > schwelle),
                    key=lambda b: -b.seconds,
                )
            )

        ergebnis.append(
            TransitionWaitingStats(
                transition=kante,
                observations=len(werte),
                minimum=sortiert[0],
                median=percentile(werte, 50.0),
                mean=sum(werte) / len(werte),
                maximum=sortiert[-1],
                threshold=schwelle,
                outliers=ausreisser,
                evaluated=bewertbar,
                percentile_used=p,
            )
        )

    return sorted(
        ergebnis,
        key=lambda stats: (-stats.outlier_count, -stats.observations, stats.transition),
    )


def all_outliers(statistiken: Sequence[TransitionWaitingStats]) -> list[WaitingTime]:
    """Alle Ausreißer über alle Kanten, absteigend nach Wartezeit."""
    gesammelt = [
        ausreisser for stats in statistiken for ausreisser in stats.outliers
    ]
    return sorted(gesammelt, key=lambda b: -b.seconds)


# --------------------------------------------------------------------------
# Seltene Pfade
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class RarePath:
    """Eine Kante, die nur in wenigen Fällen vorkommt."""

    transition: Transition
    case_count: int
    occurrences: int
    total_cases: int

    @property
    def share(self) -> float:
        return self.case_count / self.total_cases if self.total_cases else 0.0


def edge_case_coverage(cases: Mapping[str, Sequence[Event]]) -> dict[Transition, set[str]]:
    """Welche Fälle enthalten welche Kante (mindestens einmal)?"""
    abdeckung: dict[Transition, set[str]] = defaultdict(set)
    for case_id, events in cases.items():
        for links, rechts in zip(events, events[1:]):
            abdeckung[(links.activity, rechts.activity)].add(case_id)
    return dict(abdeckung)


def find_rare_paths(
    cases: Mapping[str, Sequence[Event]],
    threshold: float = DEFAULT_RARE_THRESHOLD,
) -> list[RarePath]:
    """Kanten, die in weniger als ``threshold`` der Fälle vorkommen.

    Gemessen wird in **Fällen, nicht in Häufigkeiten**: eine Kante, die in einem
    einzigen Fall fünfmal auftritt, ist ein Sonderweg dieses einen Falls und kein
    verbreiteter Pfad. Der Zähler allein würde sie fälschlich groß aussehen lassen.
    """
    if not 0.0 <= threshold <= 1.0:
        raise ValueError(f"Schwelle muss zwischen 0 und 1 liegen, war {threshold}")

    gesamt = len(cases)
    haeufigkeit: Counter = Counter()
    for events in cases.values():
        for links, rechts in zip(events, events[1:]):
            haeufigkeit[(links.activity, rechts.activity)] += 1

    selten = [
        RarePath(
            transition=kante,
            case_count=len(betroffene),
            occurrences=haeufigkeit[kante],
            total_cases=gesamt,
        )
        for kante, betroffene in edge_case_coverage(cases).items()
        if gesamt and len(betroffene) / gesamt < threshold
    ]
    return sorted(selten, key=lambda pfad: (pfad.case_count, pfad.transition))
