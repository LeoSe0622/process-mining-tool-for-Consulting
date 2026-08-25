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
    "C6": 90_000,  # 1d 1h
    "C7": 93_600,  # 1d 2h
    "C8": 90_000,
    "C9": 352_800,  # 4d 2h
    "C10": 694_800,  # 8d 1h — längster Fall
    "C11": 90_000,
    "C12": 90_000,
    "C13": 90_000,
    "C14": 82_800,  # 23h
}

ERWARTETE_EVENTZAHLEN = {
    "C1": 4, "C2": 5, "C3": 3, "C4": 2, "C5": 1, "C6": 3, "C7": 3,
    "C8": 4, "C9": 5, "C10": 3, "C11": 3, "C12": 3, "C13": 2, "C14": 2,
}


def test_dauer_je_case(ingest):
    metrics = compute_metrics(ingest.cases)
    gemessen = {case.case_id: case.duration_seconds for case in metrics.cases}
    assert gemessen == pytest.approx(ERWARTETE_DAUERN)


def test_events_je_case(ingest):
    metrics = compute_metrics(ingest.cases)
    assert {case.case_id: case.event_count for case in metrics.cases} == ERWARTETE_EVENTZAHLEN
    assert metrics.total_events == 43
    assert metrics.case_count == 14


def test_dauer_nutzt_ersten_und_letzten_zeitstempel_nach_sortierung(ingest):
    """C3 steht unsortiert in der Datei — die Dauer muss trotzdem stimmen."""
    metrics = compute_metrics(ingest.cases)
    c3 = next(case for case in metrics.cases if case.case_id == "C3")
    assert c3.first_timestamp.isoformat() == "2024-01-09T08:30:00"
    assert c3.last_timestamp.isoformat() == "2024-01-10T09:00:00"
    assert c3.duration_seconds == 88_200


def test_verteilung_der_case_dauer(ingest):
    dauer = compute_metrics(ingest.cases).duration_seconds
    assert dauer.count == 14
    assert dauer.minimum == 0
    assert dauer.maximum == 694_800
    assert dauer.median == 90_000
    assert dauer.mean == pytest.approx(163_800.0)
    assert sum(ERWARTETE_DAUERN.values()) == 2_293_200


def test_verteilung_der_event_anzahl(ingest):
    events = compute_metrics(ingest.cases).event_count
    assert (events.minimum, events.maximum, events.median) == (1, 5, 3)
    assert events.mean == pytest.approx(43 / 14)


def test_verteilung_mit_duplikaten(ingest_mit_duplikaten):
    metrics = compute_metrics(ingest_mit_duplikaten.cases)
    assert metrics.total_events == 44
    assert metrics.event_count.median == 3
    assert metrics.event_count.mean == pytest.approx(44 / 14)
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
        # Regression: der Sekundenrest wurde verschluckt, sobald Minuten da waren
        (90, "1m 30s"),
        (125, "2m 5s"),
        (3_665, "1h 1m 5s"),
        (266_415, "3d 2h 0m 15s"),
        (95_850, "1d 2h 37m 30s"),
        # unverändertes Verhalten für volle Minuten
        (0, "0m"),
        (45, "45s"),
        (1_800, "30m"),
        (82_800, "23h 0m"),
        (88_200, "1d 0h 30m"),
        (90_000, "1d 1h 0m"),
        (101_700, "1d 4h 15m"),
        (163_800, "1d 21h 30m"),
        (170_100, "1d 23h 15m"),
        (259_200, "3d 0h 0m"),
        (352_800, "4d 2h 0m"),
        (694_800, "8d 1h 0m"),
    ],
)
def test_format_duration(sekunden, erwartet):
    assert format_duration(sekunden) == erwartet


def test_format_duration_verliert_keine_sekunde():
    """Die Ausgabe muss sich verlustfrei zurückrechnen lassen."""
    for sekunden in (0, 1, 45, 90, 125, 3_665, 95_850, 266_415):
        text = format_duration(sekunden)
        faktoren = {"d": 86_400, "h": 3_600, "m": 60, "s": 1}
        summe = sum(int(teil[:-1]) * faktoren[teil[-1]] for teil in text.split())
        assert summe == sekunden, f"{text} entspricht nicht {sekunden} s"


def test_format_duration_negativ():
    assert format_duration(-90) == "-1m 30s"
