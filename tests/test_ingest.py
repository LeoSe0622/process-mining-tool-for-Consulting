"""Tests für ingest.py — Validierungsregeln V01 bis V08.

Datengrundlage der Auswertung ist ausschließlich tests/testdaten.csv; die
Sollwerte stehen in tests/testdaten_README.md.

Für die *generischen* Regeln (V06/V07/V08 und das Einlesen selbst) kommen
zusätzlich winzige, im Test selbst geschriebene CSV-Schnipsel zum Einsatz. Die
sind ebenso fest und handgeschrieben wie die Referenzdatei — sie prüfen die
Regel als Regel, nicht nur das eine Beispiel, das in testdaten.csv steht.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from src.ingest import (
    BLOCKING_RULES,
    EventLogError,
    load_event_log,
    normalize_activity,
    parse_timestamp,
    sniff_delimiter,
)


def schreibe_log(tmp_path, inhalt: str, name: str = "log.csv", encoding: str = "utf-8"):
    pfad = tmp_path / name
    pfad.write_text(inhalt, encoding=encoding)
    return pfad


# --- Mengengerüst ------------------------------------------------------------


def test_mengengeruest_geht_auf(ingest):
    """49 Datenzeilen = 43 gültige + 5 ungültige + 1 Duplikat."""
    assert ingest.total_rows == 49
    assert ingest.invalid_rows == 5
    assert ingest.duplicate_rows == 1
    assert ingest.valid_events == 43
    assert ingest.total_rows == ingest.valid_events + ingest.invalid_rows + ingest.duplicate_rows


def test_cases_und_reihenfolge(ingest):
    assert ingest.case_count == 14
    assert list(ingest.cases) == [f"C{nummer}" for nummer in range(1, 15)]
    assert [len(events) for events in ingest.cases.values()] == [
        4, 5, 3, 2, 1, 3, 3, 4, 5, 3, 3, 3, 2, 2
    ]


def test_aktivitaetsfolgen(ingest):
    folgen = {
        case_id: [event.activity for event in events]
        for case_id, events in ingest.cases.items()
    }
    assert folgen["C1"] == ["Antrag eingegangen", "Pruefung", "Genehmigung", "Auszahlung"]
    assert folgen["C2"] == [
        "Antrag eingegangen", "Pruefung", "Nachfrage", "Pruefung", "Genehmigung"
    ]
    assert folgen["C3"] == ["Antrag eingegangen", "Pruefung", "Genehmigung"]
    assert folgen["C4"] == ["Antrag eingegangen", "Genehmigung"]
    assert folgen["C5"] == ["Antrag eingegangen"]
    assert folgen["C8"] == ["Antrag eingegangen", "Pruefung", "Pruefung", "Genehmigung"]
    assert folgen["C12"] == ["Antrag eingegangen", "pruefung", "Genehmigung"]
    assert folgen["C13"] == ["Antrag eingegangen", "Genehmigung"]
    assert folgen["C14"] == ["Pruefung", "Genehmigung"]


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


def test_parse_timestamp_lehnt_mehrdeutige_us_formate_ab():
    """03/04/2024 könnte 3. April oder 4. März sein — raten wäre schlimmer als melden."""
    assert parse_timestamp("03/04/2024") is None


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


def test_v02_generisch_beliebige_verdrehung(tmp_path):
    pfad = schreibe_log(
        tmp_path,
        "case_id,activity,timestamp\n"
        "X,C,2024-03-01T12:00:00\n"
        "X,A,2024-03-01T08:00:00\n"
        "X,B,2024-03-01T10:00:00\n",
    )
    ergebnis = load_event_log(pfad)
    assert ergebnis.unsorted_cases == ["X"]
    assert [event.activity for event in ergebnis.cases["X"]] == ["A", "B", "C"]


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


def test_v03_generisch_auch_reine_leerzeichen(tmp_path):
    pfad = schreibe_log(
        tmp_path,
        "case_id,activity,timestamp\n"
        "   ,A,2024-03-01T08:00:00\n"
        "X,   ,2024-03-01T09:00:00\n"
        "X,A,2024-03-01T10:00:00\n",
    )
    ergebnis = load_event_log(pfad)
    assert len(ergebnis.issues_for("V03")) == 2
    assert ergebnis.valid_events == 1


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
    assert ergebnis.valid_events == 44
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


# --- V06: Spaltenanzahl ------------------------------------------------------


def test_v06_meldet_beide_zeilen(ingest):
    befunde = ingest.issues_for("V06")
    assert [befund.line_no for befund in befunde] == [46, 48]
    assert "4 Felder statt 3" in befunde[0].message
    assert "extra-spalte" in befunde[0].message
    assert "2 Felder statt 3" in befunde[1].message
    assert "timestamp" in befunde[1].message


def test_v06_zeilen_fallen_aus_der_analyse(ingest):
    zeilen = {event.line_no for events in ingest.cases.values() for event in events}
    assert zeilen.isdisjoint({46, 48})
    assert len(ingest.cases["C13"]) == 2
    assert len(ingest.cases["C14"]) == 2


@pytest.mark.parametrize(
    "zeile, erwartet",
    [
        ("X,A,2024-03-01T08:00:00,zuviel", "4 Felder statt 3"),
        ("X,A,2024-03-01T08:00:00,zu,viel", "5 Felder statt 3"),
        ("X,A", "2 Felder statt 3"),
        ("X", "1 Felder statt 3"),
    ],
)
def test_v06_generisch_jede_abweichende_feldzahl(tmp_path, zeile, erwartet):
    pfad = schreibe_log(tmp_path, f"case_id,activity,timestamp\n{zeile}\n")
    ergebnis = load_event_log(pfad)
    befunde = ergebnis.issues_for("V06")
    assert len(befunde) == 1
    assert erwartet in befunde[0].message
    assert ergebnis.valid_events == 0


def test_v06_greift_vor_v03(tmp_path):
    """Eine zu kurze Zeile ist ein Strukturfehler, kein leeres Pflichtfeld."""
    pfad = schreibe_log(tmp_path, "case_id,activity,timestamp\nX,A\n")
    ergebnis = load_event_log(pfad)
    assert ergebnis.issues_for("V06")
    assert not ergebnis.issues_for("V03")


# --- V07: Schreibweisen ------------------------------------------------------


def test_v07_erkennt_gross_kleinschreibung(ingest):
    befunde = ingest.issues_for("V07")
    assert len(befunde) == 1
    assert ingest.spelling_groups == [("Pruefung", "pruefung")]
    assert "'Pruefung' (13x)" in befunde[0].message
    assert "'pruefung' (1x)" in befunde[0].message


def test_v07_fuehrt_nicht_automatisch_zusammen(ingest):
    """Beide Schreibweisen bleiben getrennte Aktivitäten — Zusammenführen ist fachlich."""
    aktivitaeten = {event.activity for events in ingest.cases.values() for event in events}
    assert {"Pruefung", "pruefung"} <= aktivitaeten


def test_v07_generisch_auch_bei_innerem_leerraum(tmp_path):
    pfad = schreibe_log(
        tmp_path,
        "case_id,activity,timestamp\n"
        "X,Antrag  eingegangen,2024-03-01T08:00:00\n"
        "X,Antrag eingegangen,2024-03-01T09:00:00\n",
    )
    ergebnis = load_event_log(pfad)
    assert len(ergebnis.issues_for("V07")) == 1
    assert ergebnis.spelling_groups == [("Antrag  eingegangen", "Antrag eingegangen")]


def test_v07_meldet_nichts_bei_einheitlicher_schreibweise(tmp_path):
    pfad = schreibe_log(
        tmp_path,
        "case_id,activity,timestamp\n"
        "X,Pruefung,2024-03-01T08:00:00\n"
        "X,Freigabe,2024-03-01T09:00:00\n",
    )
    assert not load_event_log(pfad).issues_for("V07")


@pytest.mark.parametrize(
    "links, rechts",
    [("Pruefung", "pruefung"), ("Pruefung", "PRUEFUNG"), ("A  B", "A B")],
)
def test_normalize_activity_fasst_gleiches_zusammen(links, rechts):
    assert normalize_activity(links) == normalize_activity(rechts)


def test_normalize_activity_trennt_verschiedenes():
    assert normalize_activity("Pruefung") != normalize_activity("Freigabe")


# --- V08: identische Zeitstempel ---------------------------------------------


def test_v08_meldet_case_c11(ingest):
    befunde = ingest.issues_for("V08")
    assert len(befunde) == 1
    assert ingest.tied_timestamp_cases == ["C11"]
    assert "C11" in befunde[0].message
    assert "[39, 40]" in befunde[0].message


def test_v08_taucht_mit_duplikaten_auch_fuer_c3_auf(ingest_mit_duplikaten):
    """Das behaltene Duplikat trägt denselben Zeitstempel wie sein Original."""
    assert ingest_mit_duplikaten.tied_timestamp_cases == ["C3", "C11"]


def test_v08_generisch_mehrere_kollisionen(tmp_path):
    pfad = schreibe_log(
        tmp_path,
        "case_id,activity,timestamp\n"
        "X,A,2024-03-01T08:00:00\n"
        "X,B,2024-03-01T08:00:00\n"
        "X,C,2024-03-01T09:00:00\n"
        "X,D,2024-03-01T09:00:00\n"
        "Y,A,2024-03-01T08:00:00\n"
        "Y,B,2024-03-01T09:00:00\n",
    )
    ergebnis = load_event_log(pfad)
    assert ergebnis.tied_timestamp_cases == ["X"]
    meldung = ergebnis.issues_for("V08")[0].message
    assert "[2, 3]" in meldung and "[4, 5]" in meldung


def test_v08_reihenfolge_folgt_der_datei(tmp_path):
    """Bei Gleichstand entscheidet die Zeilennummer — reproduzierbar, nicht zufällig."""
    pfad = schreibe_log(
        tmp_path,
        "case_id,activity,timestamp\n"
        "X,Zweite,2024-03-01T08:00:00\n"
        "X,Erste,2024-03-01T08:00:00\n",
    )
    ergebnis = load_event_log(pfad)
    assert [event.activity for event in ergebnis.cases["X"]] == ["Zweite", "Erste"]


# --- Befundübersicht ---------------------------------------------------------


def test_befunde_pro_regel(ingest):
    assert dict(ingest.issues_by_rule()) == {
        "V01": 1, "V02": 1, "V03": 2, "V04": 1, "V05": 1, "V06": 2, "V07": 1, "V08": 1
    }
    assert len(ingest.issues) == 10


def test_jede_befundmeldung_ist_zuordenbar(ingest):
    for issue in ingest.issues:
        assert issue.rule in {f"V0{nummer}" for nummer in range(1, 9)}
        assert issue.message
        if issue.rule in {"V01", "V03", "V04", "V06"}:
            assert issue.line_no is not None, f"{issue.rule} muss eine Zeilennummer nennen"
            assert str(issue.line_no) in str(issue)


def test_blockierende_regeln_sind_die_zeilenverwerfenden(ingest):
    """V01, V03, V06 werfen eine Zeile weg; V02, V04, V05, V07, V08 nicht."""
    assert BLOCKING_RULES == {"V01", "V03", "V06"}
    blockierend = {issue.rule for issue in ingest.issues if issue.is_blocking}
    assert blockierend == {"V01", "V03", "V06"}
    verworfen = sum(1 for issue in ingest.issues if issue.is_blocking)
    assert verworfen == ingest.invalid_rows


# --- Trennzeichen, Kodierung, Fehlerfälle ------------------------------------


@pytest.mark.parametrize(
    "kopfzeile, erwartet",
    [
        ("case_id,activity,timestamp", ","),
        ("case_id;activity;timestamp", ";"),
        ("case_id\tactivity\ttimestamp", "\t"),
        ("case_id|activity|timestamp", "|"),
        ("nur_eine_spalte", ","),
    ],
)
def test_sniff_delimiter(kopfzeile, erwartet):
    assert sniff_delimiter(kopfzeile) == erwartet


def test_semikolon_datei_wird_erkannt(tmp_path):
    pfad = schreibe_log(
        tmp_path,
        "case_id;activity;timestamp\n"
        "X;Antrag;2024-03-01T08:00:00\n"
        "X;Freigabe;2024-03-01T09:00:00\n",
    )
    ergebnis = load_event_log(pfad)
    assert ergebnis.delimiter == ";"
    assert ergebnis.valid_events == 2


def test_delimiter_kann_erzwungen_werden(tmp_path):
    pfad = schreibe_log(
        tmp_path,
        "case_id;activity;timestamp\nX;Antrag;2024-03-01T08:00:00\n",
    )
    ergebnis = load_event_log(pfad, delimiter=";")
    assert ergebnis.delimiter == ";"


def test_cp1252_datei_wird_gelesen(tmp_path):
    pfad = schreibe_log(
        tmp_path,
        "case_id,activity,timestamp\n"
        "X,Prüfung,2024-03-01T08:00:00\n"
        "X,Abschluß,2024-03-01T09:00:00\n",
        encoding="cp1252",
    )
    ergebnis = load_event_log(pfad)
    assert ergebnis.encoding == "cp1252"
    assert [event.activity for event in ergebnis.cases["X"]] == ["Prüfung", "Abschluß"]


def test_fehlende_datei(tmp_path):
    with pytest.raises(EventLogError, match="nicht gefunden"):
        load_event_log(tmp_path / "gibtsnicht.csv")


def test_leere_datei(tmp_path):
    pfad = schreibe_log(tmp_path, "")
    with pytest.raises(EventLogError, match="leer"):
        load_event_log(pfad)


def test_fremde_spalten_ohne_automatik(tmp_path):
    pfad = schreibe_log(tmp_path, "fall,schritt,zeit\nA,B,2024-01-01\n")
    with pytest.raises(EventLogError, match="Standardspalten .* fehlen"):
        load_event_log(pfad, auto_map=False)


def test_fremde_spalten_werden_automatisch_erkannt(tmp_path):
    """fall/schritt/zeit sind bekannte Alias-Namen — das Log ist trotzdem lesbar."""
    pfad = schreibe_log(
        tmp_path, "fall,schritt,zeit\nA,Antrag,2024-03-01T08:00:00\nA,Freigabe,2024-03-01T09:00:00\n"
    )
    ergebnis = load_event_log(pfad)
    assert ergebnis.mapping.as_dict() == {
        "case_id": "fall",
        "activity": "schritt",
        "timestamp": "zeit",
    }
    assert ergebnis.valid_events == 2


def test_unbekannte_spalten_werden_nicht_geraten(tmp_path):
    pfad = schreibe_log(tmp_path, "spalte_a,spalte_b,spalte_c\nA,B,2024-01-01\n")
    with pytest.raises(EventLogError, match="Keine Spalte für die Rolle"):
        load_event_log(pfad)
