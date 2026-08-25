"""Tests für discovery.py — Directly-Follows-Graph und Vollständigkeits-Selbsttest."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

import pytest

from src.discovery import (
    DfgCompletenessError,
    build_dfg,
    check_dfg,
    end_activities,
    expected_transition_count,
    start_activities,
    top_transitions,
    verify_dfg,
)
from src.ingest import Event

ERWARTETER_DFG = {
    ("Antrag eingegangen", "Pruefung"): 3,
    ("Pruefung", "Genehmigung"): 3,
    ("Pruefung", "Nachfrage"): 1,
    ("Nachfrage", "Pruefung"): 1,
    ("Genehmigung", "Auszahlung"): 1,
    ("Antrag eingegangen", "Genehmigung"): 1,
}


def test_dfg_entspricht_der_referenz(ingest):
    assert dict(build_dfg(ingest.cases)) == ERWARTETER_DFG


def test_dfg_hat_sechs_kanten_mit_summe_zehn(ingest):
    dfg = build_dfg(ingest.cases)
    assert len(dfg) == 6
    assert sum(dfg.values()) == 10


# --- Der Selbsttest ----------------------------------------------------------


def test_selbsttest_besteht_auf_den_referenzdaten(ingest):
    """15 gültige Events − 5 Cases = 10 Übergänge — muss exakt aufgehen."""
    dfg = build_dfg(ingest.cases)
    ergebnis = verify_dfg(dfg, ingest.cases)
    assert ergebnis.ok
    assert ergebnis.total_events == 15
    assert ergebnis.case_count == 5
    assert ergebnis.expected_transitions == 10
    assert ergebnis.actual_transitions == 10


def test_selbsttest_besteht_auch_mit_duplikaten(ingest_mit_duplikaten):
    """16 − 5 = 11: die Rechnung muss in beiden Betriebsarten aufgehen."""
    cases = ingest_mit_duplikaten.cases
    dfg = build_dfg(cases)
    ergebnis = verify_dfg(dfg, cases)
    assert ergebnis.ok
    assert ergebnis.expected_transitions == 11
    assert dfg[("Genehmigung", "Genehmigung")] == 1


def test_erwartete_uebergaenge_ist_summe_n_minus_eins(ingest):
    assert expected_transition_count(ingest.cases) == sum(
        len(events) - 1 for events in ingest.cases.values()
    )
    assert expected_transition_count(ingest.cases) == 10


def test_selbsttest_schlaegt_bei_verlorenem_event_an(ingest):
    """Ein Event aus einem Case entfernen: der DFG muss das bemerken."""
    manipuliert = {cid: list(events) for cid, events in ingest.cases.items()}
    manipuliert["C2"].pop()  # ein Event verschwindet -> ein Übergang fehlt
    dfg_alt = build_dfg(ingest.cases)  # DFG des unversehrten Logs

    with pytest.raises(DfgCompletenessError, match="Differenz"):
        verify_dfg(dfg_alt, manipuliert)


def test_selbsttest_schlaegt_bei_verlorener_kante_an(ingest):
    """Eine Kante aus dem DFG entfernen: der Check muss die Lücke finden."""
    dfg = build_dfg(ingest.cases)
    del dfg[("Genehmigung", "Auszahlung")]

    ergebnis = check_dfg(dfg, ingest.cases)
    assert not ergebnis.ok
    assert ergebnis.actual_transitions == 9
    assert ergebnis.expected_transitions == 10
    with pytest.raises(DfgCompletenessError):
        verify_dfg(dfg, ingest.cases)


def test_selbsttest_schlaegt_bei_erfundener_kante_an(ingest):
    dfg = build_dfg(ingest.cases)
    dfg[("Pruefung", "Pruefung")] += 1
    with pytest.raises(DfgCompletenessError):
        verify_dfg(dfg, ingest.cases)


def test_selbsttest_ist_kein_assert_statement():
    """Muss auch unter ``python -O`` greifen — deshalb ein echtes raise."""
    cases = {"X": [_event("X", "A", 0), _event("X", "B", 1)]}
    with pytest.raises(DfgCompletenessError):
        verify_dfg(Counter(), cases)


def test_einzelevent_case_liefert_keinen_uebergang():
    cases = {"X": [_event("X", "A", 0)]}
    dfg = build_dfg(cases)
    assert dfg == Counter()
    assert verify_dfg(dfg, cases).ok  # 1 Event − 1 Case = 0 Übergänge


def test_leeres_log_besteht_den_selbsttest():
    assert verify_dfg(Counter(), {}).ok


# --- Top-Übergänge und Rand-Aktivitäten --------------------------------------


def test_top_transitions_sortiert_stabil(ingest):
    dfg = build_dfg(ingest.cases)
    top = top_transitions(dfg, limit=3)
    assert [anzahl for _, anzahl in top] == [3, 3, 1]
    # Gleichstand -> alphabetisch, damit der Report reproduzierbar ist
    assert top[0][0] == ("Antrag eingegangen", "Pruefung")
    assert top[1][0] == ("Pruefung", "Genehmigung")


def test_top_transitions_begrenzt_die_liste(ingest):
    dfg = build_dfg(ingest.cases)
    assert len(top_transitions(dfg, limit=2)) == 2
    assert len(top_transitions(dfg, limit=10)) == 6  # nur 6 Kanten vorhanden


def test_start_und_endaktivitaeten(ingest):
    assert dict(start_activities(ingest.cases)) == {"Antrag eingegangen": 5}
    assert dict(end_activities(ingest.cases)) == {
        "Auszahlung": 1,
        "Genehmigung": 3,
        "Antrag eingegangen": 1,
    }


def _event(case_id: str, activity: str, stunde: int) -> Event:
    return Event(
        case_id=case_id,
        activity=activity,
        timestamp=datetime(2024, 1, 1) + timedelta(hours=stunde),
        line_no=stunde + 2,
    )
