"""Tests für mapping.py — generisches Einlesen mit konfigurierbaren Spaltennamen."""

from __future__ import annotations

import pytest

from src.ingest import load_event_log
from src.mapping import (
    ColumnMapping,
    MappingError,
    detect_mapping,
    normalize_column,
    parse_map_arguments,
    resolve_mapping,
)


def schreibe_log(tmp_path, inhalt: str, name: str = "log.csv"):
    pfad = tmp_path / name
    pfad.write_text(inhalt, encoding="utf-8")
    return pfad


# --- ColumnMapping -----------------------------------------------------------


def test_standard_mapping_ist_identitaet():
    mapping = ColumnMapping()
    assert mapping.is_identity
    assert mapping.source_columns == ("case_id", "activity", "timestamp")


def test_from_dict_ergaenzt_nur_die_genannten_rollen():
    mapping = ColumnMapping.from_dict({"activity": "Schritt"})
    assert mapping.as_dict() == {
        "case_id": "case_id",
        "activity": "Schritt",
        "timestamp": "timestamp",
    }
    assert not mapping.is_identity


def test_from_dict_lehnt_unbekannte_rolle_ab():
    with pytest.raises(MappingError, match="Unbekannte Rolle"):
        ColumnMapping.from_dict({"ressource": "Bearbeiter"})


def test_from_dict_lehnt_leere_spalte_ab():
    with pytest.raises(MappingError, match="Leere Quellspalte"):
        ColumnMapping.from_dict({"activity": "   "})


def test_xes_preset():
    mapping = ColumnMapping.preset("xes")
    assert mapping.as_dict() == {
        "case_id": "case:concept:name",
        "activity": "concept:name",
        "timestamp": "time:timestamp",
    }


def test_unbekanntes_preset():
    with pytest.raises(MappingError, match="Unbekanntes Preset"):
        ColumnMapping.preset("gibtsnicht")


def test_describe_nennt_alle_rollen():
    text = ColumnMapping.preset("xes").describe()
    for rolle in ("case_id", "activity", "timestamp"):
        assert rolle in text


# --- CLI-Argumente -----------------------------------------------------------


def test_parse_map_arguments():
    assert parse_map_arguments(["activity=concept:name", "case_id=Case ID"]) == {
        "activity": "concept:name",
        "case_id": "Case ID",
    }


def test_parse_map_arguments_ohne_gleichheitszeichen():
    with pytest.raises(MappingError, match="nicht verstanden"):
        parse_map_arguments(["activity"])


def test_parse_map_arguments_behaelt_spalten_mit_doppelpunkt():
    """Nur am ERSTEN = wird getrennt — 'case:concept:name' bleibt heil."""
    assert parse_map_arguments(["case_id=case:concept:name"]) == {
        "case_id": "case:concept:name"
    }


# --- Normalisierung und Erkennung -------------------------------------------


@pytest.mark.parametrize(
    "roh, erwartet",
    [
        ("Case ID", "case_id"),
        ("  case-id  ", "case_id"),
        ("CASE_ID", "case_id"),
        ("Case.ID", "case_id"),
        ("concept:name", "concept:name"),
    ],
)
def test_normalize_column(roh, erwartet):
    assert normalize_column(roh) == erwartet


def test_detect_mapping_erkennt_xes_felder():
    mapping, notizen = detect_mapping(["case:concept:name", "concept:name", "time:timestamp"])
    assert mapping == ColumnMapping.preset("xes")
    assert len(notizen) == 3


def test_detect_mapping_erkennt_deutsche_spalten():
    mapping, _ = detect_mapping(["Fallnummer", "Aktivität", "Zeitstempel"])
    assert mapping.as_dict() == {
        "case_id": "Fallnummer",
        "activity": "Aktivität",
        "timestamp": "Zeitstempel",
    }


def test_detect_mapping_meldet_mehrdeutigkeit():
    """Zwei plausible Alias-Kandidaten für dieselbe Rolle sind kein Fall zum Raten."""
    with pytest.raises(MappingError, match="Mehrdeutig"):
        detect_mapping(["fall", "fallnummer", "activity", "timestamp"])


def test_mehrdeutigkeit_nennt_die_kandidaten_und_den_ausweg():
    with pytest.raises(MappingError) as fehler:
        detect_mapping(["fall", "fallnummer", "activity", "timestamp"])
    text = str(fehler.value)
    assert "fall" in text and "fallnummer" in text
    assert "--map case_id=" in text


def test_detect_mapping_meldet_fehlende_rolle():
    with pytest.raises(MappingError, match="Keine Spalte für die Rolle 'timestamp'"):
        detect_mapping(["case_id", "activity", "bearbeiter"])


def test_exakter_treffer_schlaegt_alias():
    """Heißt eine Spalte exakt wie die Rolle, gewinnt sie — ohne Mehrdeutigkeit."""
    mapping, _ = detect_mapping(["case_id", "fallnummer", "activity", "timestamp"][1:])
    assert mapping.case_id == "fallnummer"
    mapping2, _ = detect_mapping(["case_id", "activity", "timestamp", "trace"])
    assert mapping2.case_id == "case_id"


# --- resolve_mapping ---------------------------------------------------------


def test_resolve_bevorzugt_explizites_mapping():
    explizit = ColumnMapping(case_id="Fall", activity="Schritt", timestamp="Zeit")
    mapping, notizen = resolve_mapping(["egal"], explizit=explizit)
    assert mapping is explizit
    assert "explizit vorgegeben" in notizen[0]


def test_resolve_nimmt_standard_wenn_vorhanden():
    mapping, notizen = resolve_mapping(["case_id", "activity", "timestamp", "extra"])
    assert mapping.is_identity
    assert notizen == []


def test_resolve_ohne_automatik_meldet_fehlende_standardspalten():
    with pytest.raises(MappingError, match="automatische Erkennung ist abgeschaltet"):
        resolve_mapping(["Fall", "Schritt", "Zeit"], auto=False)


# --- Ende-zu-Ende gegen echte Dateien ---------------------------------------


def test_xes_datei_wird_gelesen(tmp_path):
    pfad = schreibe_log(
        tmp_path,
        "case:concept:name,concept:name,time:timestamp\n"
        "1,Antrag eingegangen,2024-03-01T08:00:00\n"
        "1,Pruefung,2024-03-01T10:00:00\n"
        "2,Antrag eingegangen,2024-03-02T08:00:00\n"
        "2,Pruefung,2024-03-02T09:00:00\n",
    )
    ergebnis = load_event_log(pfad)
    assert ergebnis.mapping == ColumnMapping.preset("xes")
    assert ergebnis.case_count == 2
    assert ergebnis.valid_events == 4


def test_explizites_mapping_ueberschreibt_alles(tmp_path):
    """Auch wenn Standardspalten vorhanden sind, gewinnt die explizite Angabe."""
    pfad = schreibe_log(
        tmp_path,
        "case_id,activity,timestamp,Schritt\n"
        "X,ignoriert,2024-03-01T08:00:00,Antrag\n"
        "X,ignoriert,2024-03-01T09:00:00,Freigabe\n",
    )
    ergebnis = load_event_log(pfad, mapping=ColumnMapping.from_dict({"activity": "Schritt"}))
    assert [event.activity for event in ergebnis.cases["X"]] == ["Antrag", "Freigabe"]


def test_mapping_auf_fehlende_spalte_meldet_klar(tmp_path):
    pfad = schreibe_log(tmp_path, "case_id,activity,timestamp\nX,A,2024-03-01T08:00:00\n")
    with pytest.raises(Exception, match="Pflichtspalten fehlen"):
        load_event_log(pfad, mapping=ColumnMapping.from_dict({"activity": "GibtsNicht"}))


def test_mapping_steht_im_ergebnis(ingest):
    """Auch der Standardfall führt das verwendete Mapping mit — für den Report."""
    assert ingest.mapping.is_identity
    assert ingest.mapping_notes == []
    assert ingest.delimiter == ","
