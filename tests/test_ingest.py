"""Tests für ingest.py — Validierungsregeln V01 bis V05.

Grundlage ist ausschließlich tests/testdaten.csv; die Sollwerte stehen in
tests/testdaten_README.md.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from src.ingest import EventLogError, load_event_log, parse_timestamp


# --- Mengengerüst ------------------------------------------------------------


def test_mengengeruest_geht_auf(ingest):
    """19 Datenzeilen = 15 gültige + 3 ungültige + 1 Duplikat."""
    assert ingest.total_rows == 19
    assert ingest.invalid_rows == 3
    assert ingest.duplicate_rows == 1
    assert ingest.valid_events == 15
    assert ingest.total_rows == ingest.valid_events + ingest.invalid_rows + ingest.duplicate_rows


def test_cases_und_reihenfolge(ingest):
    assert ingest.case_count == 5
    assert set(ingest.cases) == {"C1", "C2", "C3", "C4", "C5"}
    assert [len(events) for events in ingest.cases.values()] == [4, 5, 3, 2, 1]


def test_aktivitaetsfolgen(ingest):
    folgen = {
        case_id: [event.activity for event in events]
        for case_id, events in ingest.cases.items()
    }
    assert folgen["C1"] == ["Antrag eingegangen", "Pruefung", "Genehmigung", "Auszahlung"]
    assert folgen["C2"] == [
        "Antrag eingegangen",
        "Pruefung",
        "Nachfrage",
        "Pruefung",
        "Genehmigung",
    ]
    assert folgen["C3"] == ["Antrag eingegangen", "Pruefung", "Genehmigung"]
    assert folgen["C4"] == ["Antrag eingegangen", "Genehmigung"]
    assert folgen["C5"] == ["Antrag eingegangen"]


# --- V01: Zeitstempel parsebar ----------------------------------------------


def test_v01_meldet_zeile_16(ingest):
    befunde = ingest.issues_for("V01")
    assert len(befunde) == 1
    assert befunde[0].line_no == 16
    assert "nicht-ein-datum" in befunde[0].message


def test_v01_zeile_faellt_aus_der_analyse(ingest):
    zeilen = {event.line_no for events in ingest.cases.values() for event in events}
    assert 16 not in zeilen


@pytest.mark.parametrize(
    "text, erwartet",
    [
        ("2024-01-08T09:00:00", datetime(2024, 1, 8, 9, 0, 0)),
        ("2024-01-08 09:00:00", datetime(2024, 1, 8, 9, 0, 0)),
        ("2024-01-08", datetime(2024, 1, 8, 0, 0, 0)),
        ("08.01.2024 09:00", datetime(2024, 1, 8, 9, 0, 0)),
        ("2024-01-08T09:00:00Z", datetime(2024, 1, 8, 9, 0, 0)),
        ("2024-01-08T10:00:00+01:00", datetime(2024, 1, 8, 9, 0, 0)),
    ],
)
def test_parse_timestamp_akzeptiert_gaengige_formate(text, erwartet):
    assert parse_timestamp(text) == erwartet


@pytest.mark.parametrize("text", ["nicht-ein-datum", "", "   ", "32.01.2024", "2024-13-01"])
def test_parse_timestamp_lehnt_unbrauchbares_ab(text):
    assert parse_timestamp(text) is None


# --- V02: Chronologie --------------------------------------------------------


def test_v02_erkennt_unsortierten_case(ingest):
    befunde = ingest.issues_for("V02")
    assert len(befunde) == 1
    assert ingest.unsorted_cases == ["C3"]
    assert "C3" in befunde[0].message


def test_v02_zeilen_bleiben_erhalten_und_werden_umsortiert(ingest):
    """C3 steht in der Datei als 11, 12, 13 — chronologisch ist es 12, 11, 13."""
    assert [event.line_no for event in ingest.cases["C3"]] == [12, 11, 13]


def test_v02_chronologie_gilt_nach_der_sortierung_fuer_alle_cases(ingest):
    """Wird geprüft, nicht vorausgesetzt: kein Rückwärtssprung in irgendeinem Case."""
    for case_id, events in ingest.cases.items():
        zeitstempel = [event.timestamp for event in events]
        assert zeitstempel == sorted(zeitstempel), f"Case {case_id} ist nicht chronologisch"


# --- V03: Pflichtfelder ------------------------------------------------------


def test_v03_meldet_beide_zeilen(ingest):
    befunde = ingest.issues_for("V03")
    assert [befund.line_no for befund in befunde] == [18, 19]
    assert "case_id" in befunde[0].message
    assert "activity" in befunde[1].message


def test_v03_zeilen_fallen_aus_der_analyse(ingest):
    zeilen = {event.line_no for events in ingest.cases.values() for event in events}
    assert zeilen.isdisjoint({18, 19})
    assert "" not in ingest.cases


# --- V04: exakte Duplikate ---------------------------------------------------


def test_v04_meldet_duplikat_mit_verweis_auf_original(ingest):
    befunde = ingest.issues_for("V04")
    assert len(befunde) == 1
    assert befunde[0].line_no == 14
    assert "Zeile 13" in befunde[0].message


def test_v04_standard_entfernt_das_duplikat_aber_nicht_stillschweigend(ingest):
    assert ingest.duplicates_removed is True
    assert ingest.duplicate_rows == 1
    assert len(ingest.cases["C3"]) == 3
    assert ingest.issues_for("V04"), "Entfernung muss protokolliert sein"


def test_v04_keep_duplicates_behaelt_die_zeile(ingest_mit_duplikaten):
    ergebnis = ingest_mit_duplikaten
    assert ergebnis.duplicates_removed is False
    assert ergebnis.valid_events == 16
    assert [event.line_no for event in ergebnis.cases["C3"]] == [12, 11, 13, 14]
    assert len(ergebnis.issues_for("V04")) == 1


# --- V05: Cases ohne Übergang ------------------------------------------------


def test_v05_zaehlt_einzelevent_cases_separat(ingest):
    assert ingest.single_event_cases == ["C5"]
    befunde = ingest.issues_for("V05")
    assert len(befunde) == 1
    assert "C5" in befunde[0].message


def test_v05_case_bleibt_erhalten(ingest):
    """Ein Einzelevent-Case wird gezählt, nicht gelöscht — er zählt zum Mengengerüst."""
    assert "C5" in ingest.cases
    assert len(ingest.cases["C5"]) == 1


# --- Befundübersicht ---------------------------------------------------------


def test_befunde_pro_regel(ingest):
    assert dict(ingest.issues_by_rule()) == {"V01": 1, "V02": 1, "V03": 2, "V04": 1, "V05": 1}
    assert len(ingest.issues) == 6


def test_jede_befundmeldung_ist_zuordenbar(ingest):
    for issue in ingest.issues:
        assert issue.rule in {"V01", "V02", "V03", "V04", "V05"}
        assert issue.message
        if issue.rule in {"V01", "V03", "V04"}:
            assert issue.line_no is not None, f"{issue.rule} muss eine Zeilennummer nennen"
            assert str(issue.line_no) in str(issue)


# --- Fehlerfälle beim Einlesen ----------------------------------------------


def test_fehlende_datei(tmp_path):
    with pytest.raises(EventLogError, match="nicht gefunden"):
        load_event_log(tmp_path / "gibtsnicht.csv")


def test_falsche_spalten(tmp_path):
    pfad = tmp_path / "falsch.csv"
    pfad.write_text("fall,schritt,zeit\nA,B,2024-01-01\n", encoding="utf-8")
    with pytest.raises(EventLogError, match="Pflichtspalten fehlen"):
        load_event_log(pfad)
