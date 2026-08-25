"""Tests für main.py — Orchestrierung und Report-Ausgabe (Ende-zu-Ende)."""

from __future__ import annotations

import csv
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from src.main import build_report, main, run
from src.discovery import build_dfg, check_dfg
from src.metrics import compute_metrics

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def lauf(testdaten_pfad, tmp_path):
    """Kompletter Phase-1-Lauf in einen temporären Ausgabeordner."""
    report_text, pfade = run(testdaten_pfad, tmp_path / "output")
    return report_text, pfade


def test_lauf_schreibt_alle_dateien(lauf):
    _report, pfade = lauf
    assert set(pfade) == {"report", "transitions", "cases", "issues"}
    for pfad in pfade.values():
        assert pfad.is_file(), f"{pfad} wurde nicht geschrieben"
        assert pfad.stat().st_size > 0


def test_report_zeigt_das_mengengeruest(lauf):
    report, _ = lauf
    assert "gelesene Datenzeilen           : 19" in report
    assert "gültige Events in der Analyse  : 15" in report
    assert "Cases                          : 5" in report


def test_report_zeigt_den_selbsttest_mit_rechnung(lauf):
    report, _ = lauf
    assert "15 Events − 5 Cases = 10 erwartete Übergänge" in report
    assert "im DFG gezählt: 10" in report
    assert "BESTANDEN" in report


def test_report_zeigt_top_uebergaenge(lauf):
    report, _ = lauf
    assert "Antrag eingegangen → Pruefung" in report
    assert "verschiedene Kanten: 6" in report
    assert "Summe aller Häufigkeiten: 10" in report


def test_report_zeigt_dauerverteilung(lauf):
    report, _ = lauf
    assert "1d 23h 15m" in report  # C1
    assert "3d 0h 0m" in report  # C2 = Maximum
    assert "1d 10h 24m" in report  # Durchschnitt


def test_report_weist_alle_validierungsregeln_aus(lauf):
    report, _ = lauf
    for regel, anzahl in (("V01", 1), ("V02", 1), ("V03", 2), ("V04", 1), ("V05", 1)):
        assert f"{regel}  {anzahl:>3}" in report, f"{regel} fehlt im Report"
    assert "Zeile 16" in report and "Zeile 18" in report and "Zeile 14" in report


def test_transitions_csv_enthaelt_alle_kanten(lauf):
    _report, pfade = lauf
    with pfade["transitions"].open(encoding="utf-8", newline="") as handle:
        zeilen = list(csv.DictReader(handle))
    assert len(zeilen) == 6
    assert sum(int(zeile["count"]) for zeile in zeilen) == 10
    assert zeilen[0] == {
        "from_activity": "Antrag eingegangen",
        "to_activity": "Pruefung",
        "count": "3",
    }


def test_cases_csv_enthaelt_alle_cases(lauf):
    _report, pfade = lauf
    with pfade["cases"].open(encoding="utf-8", newline="") as handle:
        zeilen = {zeile["case_id"]: zeile for zeile in csv.DictReader(handle)}
    assert set(zeilen) == {"C1", "C2", "C3", "C4", "C5"}
    assert zeilen["C2"]["duration_seconds"] == "259200"
    assert zeilen["C5"]["event_count"] == "1"


def test_issues_csv_enthaelt_alle_befunde(lauf):
    _report, pfade = lauf
    with pfade["issues"].open(encoding="utf-8", newline="") as handle:
        zeilen = list(csv.DictReader(handle))
    assert len(zeilen) == 6
    assert {zeile["rule"] for zeile in zeilen} == {"V01", "V02", "V03", "V04", "V05"}


def test_report_ist_reproduzierbar(ingest):
    """Gleicher Input, gleicher Zeitstempel -> byte-gleicher Report."""
    dfg = build_dfg(ingest.cases)
    check = check_dfg(dfg, ingest.cases)
    metrics = compute_metrics(ingest.cases)
    zeitpunkt = datetime(2024, 2, 1, 12, 0, 0)
    erster = build_report(ingest, dfg, check, metrics, created_at=zeitpunkt)
    zweiter = build_report(ingest, dfg, check, metrics, created_at=zeitpunkt)
    assert erster == zweiter


def test_cli_endet_mit_null(testdaten_pfad, tmp_path, capsys):
    code = main([str(testdaten_pfad), "-o", str(tmp_path / "output"), "--quiet"])
    assert code == 0
    assert "geschrieben:" in capsys.readouterr().out


def test_cli_meldet_fehlende_datei(tmp_path, capsys):
    code = main([str(tmp_path / "fehlt.csv"), "-o", str(tmp_path / "output")])
    assert code == 1
    assert "FEHLER beim Einlesen" in capsys.readouterr().err


def test_cli_keep_duplicates_aendert_das_ergebnis(testdaten_pfad, tmp_path):
    report_text, _ = run(testdaten_pfad, tmp_path / "output", keep_duplicates=True)
    assert "16 Events − 5 Cases = 11 erwartete Übergänge" in report_text
    assert "beibehalten" in report_text


def test_fehlermeldung_ueberlebt_eine_cp1252_konsole(tmp_path):
    """Regression: Fehlermeldungen enthalten Zeichen wie → und −.

    Auf einer Windows-Konsole mit cp1252 ist das nicht kodierbar. Wird stderr
    nicht auf UTF-8 umgestellt, stirbt genau der Fehlerpfad mit einem
    UnicodeEncodeError, statt die Ursache zu zeigen.
    """
    log = tmp_path / "kaputter_header.csv"
    log.write_text("case_id,activity,zeit→stempel\nC1,A,2024-01-01\n", encoding="utf-8")

    ergebnis = subprocess.run(
        [sys.executable, "-m", "src.main", str(log), "-o", str(tmp_path / "output")],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
    )
    assert ergebnis.returncode == 1
    assert "Pflichtspalten fehlen" in ergebnis.stderr
    assert "UnicodeEncodeError" not in ergebnis.stderr
    assert "Traceback" not in ergebnis.stderr
