"""Tests für metrics.py — Case-Dauer und Event-Anzahl."""

from __future__ import annotations

import pytest

from src.metrics import compute_metrics, format_duration, summarize

# Sollwerte aus tests/testdaten_README.md
ERWARTETE_DAUERN = {
    "C1": 170_100,  # 1d 23h 15m
    "C2": 259_200,  # 3d
    "C3": 88_200,  # 1d 0h 30m
    "C4": 101_700,  # 1d 4h 15m
    "C5": 0,  # Einzelevent
}


def test_dauer_je_case(ingest):
    metrics = compute_metrics(ingest.cases)
    gemessen = {case.case_id: case.duration_seconds for case in metrics.cases}
    assert gemessen == pytest.approx(ERWARTETE_DAUERN)


def test_events_je_case(ingest):
    metrics = compute_metrics(ingest.cases)
    assert {case.case_id: case.event_count for case in metrics.cases} == {
        "C1": 4,
        "C2": 5,
        "C3": 3,
        "C4": 2,
        "C5": 1,
    }
    assert metrics.total_events == 15
    assert metrics.case_count == 5


def test_dauer_nutzt_ersten_und_letzten_zeitstempel_nach_sortierung(ingest):
    """C3 steht unsortiert in der Datei — die Dauer muss trotzdem stimmen."""
    metrics = compute_metrics(ingest.cases)
    c3 = next(case for case in metrics.cases if case.case_id == "C3")
    assert c3.first_timestamp.isoformat() == "2024-01-09T08:30:00"
    assert c3.last_timestamp.isoformat() == "2024-01-10T09:00:00"
    assert c3.duration_seconds == 88_200


def test_verteilung_der_case_dauer(ingest):
    dauer = compute_metrics(ingest.cases).duration_seconds
    assert dauer.count == 5
    assert dauer.minimum == 0
    assert dauer.maximum == 259_200
    assert dauer.median == 101_700
    assert dauer.mean == pytest.approx(123_840.0)


def test_verteilung_der_event_anzahl(ingest):
    events = compute_metrics(ingest.cases).event_count
    assert (events.minimum, events.maximum, events.median) == (1, 5, 3)
    assert events.mean == pytest.approx(3.0)


def test_verteilung_mit_duplikaten(ingest_mit_duplikaten):
    metrics = compute_metrics(ingest_mit_duplikaten.cases)
    assert metrics.total_events == 16
    assert metrics.event_count.median == 4
    assert metrics.event_count.mean == pytest.approx(3.2)
    # Ein Duplikat bringt keinen neuen Zeitpunkt -> Dauern bleiben unverändert
    assert {case.case_id: case.duration_seconds for case in metrics.cases} == pytest.approx(
        ERWARTETE_DAUERN
    )


def test_summarize_bei_leerer_eingabe():
    assert summarize([]) is None


def test_summarize_mittelt_median_bei_gerader_anzahl():
    zusammenfassung = summarize([1, 2, 3, 4])
    assert zusammenfassung.median == 2.5
    assert zusammenfassung.mean == 2.5


def test_compute_metrics_ohne_cases():
    metrics = compute_metrics({})
    assert metrics.cases == []
    assert metrics.duration_seconds is None
    assert metrics.event_count is None


@pytest.mark.parametrize(
    "sekunden, erwartet",
    [
        (0, "0m"),
        (45, "45s"),
        (1_800, "30m"),
        (88_200, "1d 0h 30m"),
        (101_700, "1d 4h 15m"),
        (170_100, "1d 23h 15m"),
        (259_200, "3d 0h 0m"),
        (123_840, "1d 10h 24m"),
    ],
)
def test_format_duration(sekunden, erwartet):
    assert format_duration(sekunden) == erwartet
