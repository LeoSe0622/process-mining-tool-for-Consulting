"""Tests für main.py — Orchestrierung, CLI und Report-Ausgabe (Ende-zu-Ende)."""

from __future__ import annotations

import csv
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from src.main import AnalysisConfig, analyse, build_report, config_from_args, main, parse_args, run
from src.mapping import ColumnMapping, MappingError

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def lauf(testdaten_pfad, tmp_path):
    """Kompletter Lauf in einen temporären Ausgabeordner.

    Ohne Grafik: welche Bilddateien entstehen, hängt davon ab, ob das
    Graphviz-Systemprogramm installiert ist. Diese Tests prüfen Report und
    CSV-Ausgaben und sollen davon unabhängig sein — die Grafik hat eigene Tests.
    """
    ergebnis = run(testdaten_pfad, tmp_path / "output", AnalysisConfig(graphics=False))
    return ergebnis.report, ergebnis.files


def test_lauf_schreibt_alle_dateien(lauf):
    _report, pfade = lauf
    assert set(pfade) == {
        "report", "transitions", "cases", "variants", "rework",
        "waiting_times", "outliers", "rare_paths", "issues",
    }
    for pfad in pfade.values():
        assert pfad.is_file(), f"{pfad} wurde nicht geschrieben"
        assert pfad.stat().st_size > 0


# --- Reportinhalt ------------------------------------------------------------


def test_report_zeigt_das_mengengeruest(lauf):
    report, _ = lauf
    assert "gelesene Datenzeilen           : 49" in report
    assert "gültige Events in der Analyse  : 43" in report
    assert "Cases                          : 14" in report
    assert "Prozessvarianten               : 8" in report


def test_report_zeigt_beide_selbsttests(lauf):
    report, _ = lauf
    assert "43 Events − 14 Cases = 29 erwartete Übergänge" in report
    assert "im DFG gezählt: 29" in report
    assert "Ergebnis: BESTANDEN" in report
    assert "Varianten-Selbsttest: 14 einsortierte Fälle = 14 Cases — BESTANDEN" in report


def test_report_zeigt_top_uebergaenge(lauf):
    report, _ = lauf
    assert "Pruefung → Genehmigung" in report
    assert "verschiedene Kanten: 9" in report
    assert "Summe aller Häufigkeiten: 29" in report


def test_report_zeigt_dauerverteilung(lauf):
    report, _ = lauf
    assert "8d 1h 0m (694.800 s)" in report  # Maximum
    assert "1d 1h 0m (90.000 s)" in report  # Median
    assert "1d 21h 30m (163.800 s)" in report  # Durchschnitt


def test_report_zeigt_varianten_und_happy_path(lauf):
    report, _ = lauf
    assert "6. PROZESSVARIANTEN" in report
    assert "14 Fälle verteilen sich auf 8 verschiedene Varianten." in report
    assert "Happy Path — häufigste Variante, 5 von 14 Fällen (35,7 %)" in report
    assert "Antrag eingegangen → Pruefung → Genehmigung" in report
    assert "Die häufigsten 3 Varianten decken 64,3 % aller Fälle ab." in report


def test_report_zeigt_rework(lauf):
    report, _ = lauf
    assert "7. REWORK" in report
    assert "Direkte Wiederholungen zählen nicht." in report
    assert "C2, C9" in report


def test_report_zeigt_wartezeit_ausreisser(lauf):
    report, _ = lauf
    assert "8. WARTEZEIT-AUSREISSER (über dem 90. Perzentil je Kante)" in report
    assert "2 Ausreißer im Einzelnen:" in report
    assert "Case C10 | 7d 0h 0m (Zeilen 36 -> 37)" in report
    assert "Case C9 | 2d 20h 0m (Zeilen 34 -> 35)" in report
    assert "n. b." in report  # nicht bewertbare Kanten werden ausgewiesen


def test_report_erklaert_warum_es_keine_seltenen_pfade_gibt(lauf):
    """Kein Befund ist ein Ergebnis — der Report muss die Arithmetik dazu zeigen."""
    report, _ = lauf
    assert "9. SELTENE PFADE (Kanten in unter 1,0 % der Fälle)" in report
    assert "keine seltenen Pfade unter dieser Schwelle" in report
    assert "kommt in 1 von 14 Fällen vor (7,1 %)" in report
    assert "sie greift erst ab 101 Fällen" in report


def test_report_weist_alle_validierungsregeln_aus(lauf):
    report, _ = lauf
    erwartet = {"V01": 1, "V02": 1, "V03": 2, "V04": 1, "V05": 1, "V06": 2, "V07": 1, "V08": 1}
    for regel, anzahl in erwartet.items():
        assert f"{regel}  {anzahl:>3}" in report, f"{regel} fehlt im Report"
    assert "gesamt   10" in report
    for zeile in ("Zeile 14", "Zeile 16", "Zeile 18", "Zeile 46", "Zeile 48"):
        assert zeile in report


def test_report_zeigt_das_mapping(lauf):
    report, _ = lauf
    assert "Spalten-Mapping : case_id <- 'case_id'" in report
    assert "Trennzeichen    : ',' | Kodierung: utf-8-sig" in report


# --- CSV-Ausgaben ------------------------------------------------------------


def lies_csv(pfad: Path) -> list[dict]:
    with pfad.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_transitions_csv(lauf):
    _report, pfade = lauf
    zeilen = lies_csv(pfade["transitions"])
    assert len(zeilen) == 9
    assert sum(int(zeile["count"]) for zeile in zeilen) == 29
    assert zeilen[0] == {
        "from_activity": "Pruefung",
        "to_activity": "Genehmigung",
        "count": "10",
    }


def test_cases_csv(lauf):
    _report, pfade = lauf
    zeilen = {zeile["case_id"]: zeile for zeile in lies_csv(pfade["cases"])}
    assert len(zeilen) == 14
    assert zeilen["C10"]["duration_seconds"] == "694800"
    assert zeilen["C5"]["event_count"] == "1"


def test_variants_csv(lauf):
    _report, pfade = lauf
    zeilen = lies_csv(pfade["variants"])
    assert len(zeilen) == 8
    assert sum(int(zeile["case_count"]) for zeile in zeilen) == 14
    assert zeilen[0]["sequence"] == "Antrag eingegangen -> Pruefung -> Genehmigung"
    assert zeilen[0]["cases"] == "C3 C6 C7 C10 C11"


def test_rework_csv(lauf):
    _report, pfade = lauf
    zeilen = lies_csv(pfade["rework"])
    assert zeilen == [
        {"activity": "Pruefung", "case_count": "2", "repetitions": "2", "cases": "C2 C9"}
    ]


def test_waiting_times_csv(lauf):
    _report, pfade = lauf
    zeilen = {(z["from_activity"], z["to_activity"]): z for z in lies_csv(pfade["waiting_times"])}
    assert len(zeilen) == 9
    bewertet = zeilen[("Antrag eingegangen", "Pruefung")]
    assert bewertet["observations"] == "9"
    assert bewertet["evaluated"] == "1"
    assert bewertet["threshold_seconds"] == "140400"
    unbewertet = zeilen[("Genehmigung", "Auszahlung")]
    assert unbewertet["evaluated"] == "0"
    assert unbewertet["threshold_seconds"] == ""


def test_outliers_csv(lauf):
    _report, pfade = lauf
    zeilen = lies_csv(pfade["outliers"])
    assert len(zeilen) == 2
    assert zeilen[0]["case_id"] == "C10"
    assert zeilen[0]["seconds"] == "604800"
    assert (zeilen[0]["from_line"], zeilen[0]["to_line"]) == ("36", "37")


def test_rare_paths_csv_ist_leer_bei_ein_prozent(lauf):
    _report, pfade = lauf
    assert lies_csv(pfade["rare_paths"]) == []


def test_issues_csv(lauf):
    _report, pfade = lauf
    zeilen = lies_csv(pfade["issues"])
    assert len(zeilen) == 10
    assert {zeile["rule"] for zeile in zeilen} == {f"V0{n}" for n in range(1, 9)}
    blockierend = {zeile["rule"] for zeile in zeilen if zeile["blocking"] == "1"}
    assert blockierend == {"V01", "V03", "V06"}


# --- Konfiguration -----------------------------------------------------------


def test_report_ist_reproduzierbar(testdaten_pfad):
    """Gleicher Input, gleicher Zeitstempel -> byte-gleicher Report."""
    ergebnis = analyse(testdaten_pfad)
    zeitpunkt = datetime(2024, 2, 1, 12, 0, 0)
    assert build_report(ergebnis, created_at=zeitpunkt) == build_report(
        ergebnis, created_at=zeitpunkt
    )


def test_keep_duplicates_aendert_das_ergebnis(testdaten_pfad, tmp_path):
    config = AnalysisConfig(keep_duplicates=True, graphics=False)
    report_text = run(testdaten_pfad, tmp_path / "output", config).report
    assert "44 Events − 14 Cases = 30 erwartete Übergänge" in report_text
    assert "beibehalten" in report_text
    assert "Prozessvarianten               : 9" in report_text


def test_rare_threshold_ist_einstellbar(testdaten_pfad, tmp_path):
    config = AnalysisConfig(rare_threshold=0.10, graphics=False)
    ergebnis = run(testdaten_pfad, tmp_path / "output", config)
    assert "9. SELTENE PFADE (Kanten in unter 10,0 % der Fälle)" in ergebnis.report
    assert len(lies_csv(ergebnis.files["rare_paths"])) == 4


def test_top_begrenzt_uebergaenge_und_varianten(testdaten_pfad, tmp_path):
    config = AnalysisConfig(top=2, graphics=False)
    report_text = run(testdaten_pfad, tmp_path / "output", config).report
    assert "3. TOP-2 ÜBERGÄNGE" in report_text
    assert "... und 6 weitere Varianten" in report_text


# --- Anbindung des visuellen Reports ----------------------------------------


def test_lauf_erzeugt_bilder_und_quellen(testdaten_pfad, tmp_path):
    ergebnis = run(testdaten_pfad, tmp_path / "output")
    for schluessel in (
        "prozesslandkarte", "prozesslandkarte_dot",
        "varianten_vergleich", "varianten_vergleich_dot",
    ):
        assert ergebnis.files[schluessel].is_file()
    assert ergebnis.warnings == []


def test_lauf_braucht_keine_externe_abhaengigkeit(testdaten_pfad, tmp_path):
    """Weder das Paket 'graphviz' noch das Programm 'dot' dürfen nötig sein.

    Regression: früher hing die Bilderzeugung an beidem. Jetzt entstehen DOT und
    SVG im Tool selbst — ein Import von 'graphviz' darf nirgends mehr auftauchen.
    """
    import importlib.util

    assert importlib.util.find_spec("graphviz") is None, (
        "Das Paket 'graphviz' ist installiert — der Test kann die Unabhängigkeit "
        "dann nicht mehr beweisen."
    )
    ergebnis = run(testdaten_pfad, tmp_path / "output")
    assert ergebnis.files["prozesslandkarte"].is_file()
    assert ergebnis.files["varianten_vergleich"].is_file()


def test_no_graphics_erzeugt_keine_bilder(testdaten_pfad, tmp_path):
    ergebnis = run(testdaten_pfad, tmp_path / "output", AnalysisConfig(graphics=False))
    assert not any(schluessel.startswith("prozesslandkarte") for schluessel in ergebnis.files)
    assert ergebnis.warnings == []


def test_cli_no_graphics(testdaten_pfad, tmp_path, capsys):
    code = main([str(testdaten_pfad), "-o", str(tmp_path / "output"), "--no-graphics", "--quiet"])
    assert code == 0
    assert "prozesslandkarte" not in capsys.readouterr().out


def test_cli_erzeugt_svg(testdaten_pfad, tmp_path, capsys):
    code = main([str(testdaten_pfad), "-o", str(tmp_path / "output"), "--quiet"])
    assert code == 0
    ausgabe = capsys.readouterr()
    assert "prozesslandkarte.svg" in ausgabe.out
    assert ausgabe.err == ""


def test_config_aus_cli_argumenten():
    config = config_from_args(
        parse_args(["--map", "activity=Schritt", "--percentile", "95", "--top", "3"])
    )
    assert config.mapping.activity == "Schritt"
    assert config.percentile == 95.0
    assert config.top == 3


def test_config_preset_und_map_kombiniert():
    config = config_from_args(
        parse_args(["--mapping-preset", "xes", "--map", "timestamp=Zeitpunkt"])
    )
    assert config.mapping.case_id == "case:concept:name"
    assert config.mapping.timestamp == "Zeitpunkt"


@pytest.mark.parametrize(
    "argumente",
    [
        ["--top", "0"],
        ["--percentile", "101"],
        ["--min-observations", "0"],
        ["--rare-threshold", "2"],
    ],
)
def test_config_lehnt_unsinnige_werte_ab(argumente):
    with pytest.raises(MappingError):
        config_from_args(parse_args(argumente))


def test_analyse_mit_explizitem_mapping(tmp_path):
    log = tmp_path / "xes.csv"
    log.write_text(
        "case:concept:name,concept:name,time:timestamp\n"
        "1,Antrag,2024-03-01T08:00:00\n"
        "1,Freigabe,2024-03-01T10:00:00\n",
        encoding="utf-8",
    )
    ergebnis = analyse(log, AnalysisConfig(mapping=ColumnMapping.preset("xes")))
    assert ergebnis.ingest.valid_events == 2
    assert ergebnis.check.ok


# --- CLI ---------------------------------------------------------------------


def test_cli_endet_mit_null(testdaten_pfad, tmp_path, capsys):
    code = main([str(testdaten_pfad), "-o", str(tmp_path / "output"), "--quiet"])
    assert code == 0
    assert "geschrieben:" in capsys.readouterr().out


def test_cli_meldet_fehlende_datei(tmp_path, capsys):
    code = main([str(tmp_path / "fehlt.csv"), "-o", str(tmp_path / "output")])
    assert code == 1
    assert "FEHLER beim Einlesen" in capsys.readouterr().err


def test_cli_meldet_konfigurationsfehler(testdaten_pfad, tmp_path, capsys):
    code = main([str(testdaten_pfad), "-o", str(tmp_path / "output"), "--top", "0"])
    assert code == 3
    assert "FEHLER in der Konfiguration" in capsys.readouterr().err


def test_cli_mapping_durchgereicht(tmp_path, capsys):
    log = tmp_path / "fremd.csv"
    log.write_text(
        "Fall,Schritt,Wann\n1,Antrag,2024-03-01T08:00:00\n1,Freigabe,2024-03-01T10:00:00\n",
        encoding="utf-8",
    )
    code = main(
        [
            str(log),
            "-o",
            str(tmp_path / "output"),
            "--map", "case_id=Fall",
            "--map", "activity=Schritt",
            "--map", "timestamp=Wann",
            "--quiet",
        ]
    )
    assert code == 0
    bericht = (tmp_path / "output" / "report.txt").read_text(encoding="utf-8")
    assert "activity <- 'Schritt'" in bericht


def test_fehlermeldung_ueberlebt_eine_cp1252_konsole(tmp_path):
    """Regression: Fehlermeldungen enthalten Zeichen wie → und −.

    Auf einer Windows-Konsole mit cp1252 ist das nicht kodierbar. Wird stderr
    nicht auf UTF-8 umgestellt, stirbt genau der Fehlerpfad mit einem
    UnicodeEncodeError, statt die Ursache zu zeigen.
    """
    log = tmp_path / "kaputter_header.csv"
    log.write_text("spalte→a,spalte_b,spalte_c\nC1,A,2024-01-01\n", encoding="utf-8")

    ergebnis = subprocess.run(
        [sys.executable, "-m", "src.main", str(log), "-o", str(tmp_path / "output")],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "cp1252"},
    )
    assert ergebnis.returncode == 1
    assert "Keine Spalte für die Rolle" in ergebnis.stderr
    assert "UnicodeEncodeError" not in ergebnis.stderr
    assert "Traceback" not in ergebnis.stderr
