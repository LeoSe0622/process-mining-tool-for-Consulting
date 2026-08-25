"""Directly-Follows-Graph (DFG) plus eingebauter Vollständigkeits-Selbsttest.

Der DFG ist das automatisch erzeugte Prozessdiagramm: für jedes Paar von
Aktivitäten, die in einem Case direkt aufeinander folgen, wird ein Zähler
erhöht. Ergebnis ist eine Kantenliste mit Häufigkeiten.

Selbsttest — die Kernidee: ein Case mit n Events hat genau n−1 Übergänge.
Über alle Cases summiert muss deshalb gelten

    Summe aller Kantenhäufigkeiten == Anzahl gültiger Events − Anzahl Cases

Geht diese Rechnung nicht auf, ist ein Case falsch sortiert oder ein Event
verloren gegangen. Das ist ein Beweis für Vollständigkeit, kein Bauchgefühl —
und deshalb als harter Check implementiert, nicht als Kommentar.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Mapping, Sequence

from .ingest import Event

Transition = tuple[str, str]


class DfgCompletenessError(AssertionError):
    """Der DFG-Selbsttest ist fehlgeschlagen — der Graph ist nicht vertrauenswürdig."""


@dataclass(frozen=True)
class DfgCheck:
    """Ergebnis des Selbsttests, damit der Report die Rechnung zeigen kann."""

    total_events: int
    case_count: int
    expected_transitions: int
    actual_transitions: int

    @property
    def ok(self) -> bool:
        return self.expected_transitions == self.actual_transitions

    @property
    def formula(self) -> str:
        return (
            f"{self.total_events} Events − {self.case_count} Cases "
            f"= {self.expected_transitions} erwartete Übergänge; "
            f"im DFG gezählt: {self.actual_transitions}"
        )


def activity_sequence(events: Sequence[Event]) -> list[str]:
    """Die Aktivitätsfolge eines Case in chronologischer Reihenfolge."""
    return [event.activity for event in events]


def build_dfg(cases: Mapping[str, Sequence[Event]]) -> Counter:
    """Zählt für jedes direkt aufeinanderfolgende Aktivitätspaar: DFG[(A, B)] += 1."""
    dfg: Counter = Counter()
    for events in cases.values():
        folge = activity_sequence(events)
        for a, b in zip(folge, folge[1:]):
            dfg[(a, b)] += 1
    return dfg


def expected_transition_count(cases: Mapping[str, Sequence[Event]]) -> int:
    """Erwartete Übergänge: Summe (n_events − 1) über alle Cases."""
    return sum(max(len(events) - 1, 0) for events in cases.values())


def check_dfg(dfg: Mapping[Transition, int], cases: Mapping[str, Sequence[Event]]) -> DfgCheck:
    """Führt den Selbsttest aus und liefert die Rechnung zurück (ohne zu werfen)."""
    total_events = sum(len(events) for events in cases.values())
    return DfgCheck(
        total_events=total_events,
        case_count=len(cases),
        expected_transitions=total_events - len(cases),
        actual_transitions=sum(dfg.values()),
    )


def verify_dfg(dfg: Mapping[Transition, int], cases: Mapping[str, Sequence[Event]]) -> DfgCheck:
    """Wie :func:`check_dfg`, wirft aber bei Abweichung.

    Bewusst ein ``raise`` statt eines ``assert``-Statements: ``assert`` wird bei
    ``python -O`` entfernt: genau der Check, der Vollständigkeit garantieren
    soll, wäre dann im Produktivlauf stillschweigend abgeschaltet.
    """
    ergebnis = check_dfg(dfg, cases)
    if not ergebnis.ok:
        differenz = ergebnis.actual_transitions - ergebnis.expected_transitions
        raise DfgCompletenessError(
            "DFG-Selbsttest fehlgeschlagen: " + ergebnis.formula + f" (Differenz {differenz:+d}). "
            "Ein Case mit n Events muss genau n−1 Übergänge liefern; die Abweichung "
            "bedeutet ein verlorenes Event oder eine fehlerhafte Sortierung."
        )
    return ergebnis


def top_transitions(dfg: Mapping[Transition, int], limit: int = 10) -> list[tuple[Transition, int]]:
    """Die häufigsten Übergänge, absteigend nach Anzahl.

    Bei Gleichstand wird alphabetisch nach (A, B) sortiert, damit der Report bei
    unverändertem Input reproduzierbar bleibt.
    """
    return sorted(dfg.items(), key=lambda item: (-item[1], item[0]))[:limit]


def activities(cases: Mapping[str, Sequence[Event]]) -> list[str]:
    """Alle im Log vorkommenden Aktivitäten, alphabetisch."""
    gefunden: set[str] = set()
    for events in cases.values():
        gefunden.update(activity_sequence(events))
    return sorted(gefunden)


def start_activities(cases: Mapping[str, Sequence[Event]]) -> Counter:
    """Wie oft eine Aktivität einen Case eröffnet."""
    return Counter(events[0].activity for events in cases.values() if events)


def end_activities(cases: Mapping[str, Sequence[Event]]) -> Counter:
    """Wie oft eine Aktivität einen Case abschließt."""
    return Counter(events[-1].activity for events in cases.values() if events)
