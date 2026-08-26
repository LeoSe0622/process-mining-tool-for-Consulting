"""Tests für webapp.py — die lokale Weboberfläche.

Getestet wird gegen einen **echten Server**: er läuft in einem Thread auf einem
freien Port (``port=0``), die Anfragen gehen über HTTP. Damit sind Routing,
Statuscodes, Header und Pfadprüfung wirklich geprüft und nicht nur die
Handler-Funktionen für sich.

Datengrundlage der Analyse bleibt ``tests/testdaten.csv``; die erwarteten Zahlen
stehen in ``tests/testdaten_README.md``.
"""

from __future__ import annotations

import http.client
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from src.webapp import DEFAULT_PORT, create_server, main, serve_in_thread

ERWARTETE_DATEIEN = {
    "report.txt",
    "transitions.csv",
    "cases.csv",
    "variants.csv",
    "rework.csv",
    "waiting_times.csv",
    "waiting_time_outliers.csv",
    "rare_paths.csv",
    "validation_issues.csv",
    "prozesslandkarte.svg",
    "prozesslandkarte.dot",
    "varianten_vergleich.svg",
    "varianten_vergleich.dot",
}


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """Ein laufender Server auf einem freien Port, mit eigenem Ausgabeordner."""
    ausgabe = tmp_path_factory.mktemp("weboutput")
    instanz = create_server(port=0, output_dir=ausgabe, quiet=True)
    serve_in_thread(instanz)
    try:
        yield instanz
    finally:
        instanz.shutdown()
        instanz.server_close()


@pytest.fixture(scope="module")
def basis(server) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}"


@pytest.fixture(scope="module")
def output_dir(server) -> Path:
    return server.output_dir


def hole(basis: str, pfad: str) -> tuple[int, str, dict]:
    """Normale Anfrage über urllib; gibt Status, Text und Header zurück."""
    try:
        with urllib.request.urlopen(basis + pfad) as antwort:
            return antwort.status, antwort.read().decode("utf-8"), dict(antwort.headers)
    except urllib.error.HTTPError as fehler:
        return fehler.code, fehler.read().decode("utf-8"), dict(fehler.headers)


def hole_bytes(basis: str, pfad: str) -> tuple[int, bytes, dict]:
    """Wie :func:`hole`, aber ohne Dekodierung — für Downloads.

    ``Path.read_text`` würde ``\\r\\n`` zu ``\\n`` normalisieren; ein Download muss
    die Datei aber Byte für Byte unverändert liefern.
    """
    with urllib.request.urlopen(basis + pfad) as antwort:
        return antwort.status, antwort.read(), dict(antwort.headers)


def hole_roh(port: int, pfad: str) -> tuple[int, str]:
    """Anfrage mit unverändertem Pfad — urllib würde ``..`` vorher auflösen."""
    verbindung = http.client.HTTPConnection("127.0.0.1", port)
    verbindung.putrequest("GET", pfad)
    verbindung.endheaders()
    antwort = verbindung.getresponse()
    koerper = antwort.read().decode("utf-8", "replace")
    verbindung.close()
    return antwort.status, koerper


def analyse_url(pfad: str) -> str:
    return "/analyze?" + urllib.parse.urlencode({"path": pfad})


@pytest.fixture(scope="module")
def ergebnisseite(basis, testdaten_pfad) -> str:
    status, seite, _ = hole(basis, analyse_url(str(testdaten_pfad)))
    assert status == 200
    return seite


# --- Startseite --------------------------------------------------------------


def test_startseite_zeigt_das_formular(basis):
    status, seite, header = hole(basis, "/")
    assert status == 200
    assert "text/html" in header["Content-Type"]
    assert '<form action="/analyze"' in seite
    assert 'name="path"' in seite
    assert "<button" in seite


def test_unbekannte_adresse_ergibt_404_mit_formular(basis):
    status, seite, _ = hole(basis, "/gibtsnicht")
    assert status == 404
    assert "Unbekannte Adresse" in seite
    assert "<form" in seite  # der Nutzer kann direkt weitermachen


# --- Analyse -----------------------------------------------------------------


def test_analyse_zeigt_die_bekannten_zahlen(ergebnisseite):
    """Dieselben Sollwerte wie report.txt — nur als HTML."""
    assert "43" in ergebnisseite  # gültige Events
    assert "14" in ergebnisseite  # Cases
    assert "BESTANDEN" in ergebnisseite
    assert "43 Events − 14 Cases = 29 erwartete Übergänge" in ergebnisseite


def test_analyse_zeigt_alle_abschnitte(ergebnisseite):
    for ueberschrift in (
        "Mengengerüst und Selbsttest",
        "Häufigste Übergänge",
        "Prozessvarianten",
        "Rework",
        "Wartezeit-Ausreißer",
        "Seltene Pfade",
        "Fälle im Detail",
        "Validierungsbefunde",
    ):
        assert ueberschrift in ergebnisseite, f"Abschnitt fehlt: {ueberschrift}"


def test_analyse_zeigt_happy_path_und_varianten(ergebnisseite):
    assert "Happy Path" in ergebnisseite
    assert "Antrag eingegangen → Pruefung → Genehmigung" in ergebnisseite
    assert "35,7 %" in ergebnisseite


def test_analyse_zeigt_rework_und_ausreisser(ergebnisseite):
    assert "C2, C9" in ergebnisseite  # Rework-Fälle
    assert "7d 0h 0m" in ergebnisseite  # Ausreißer C10
    assert "n. b." in ergebnisseite  # nicht bewertbare Kanten


def test_analyse_erklaert_fehlende_seltene_pfade(ergebnisseite):
    assert "Kein Befund" in ergebnisseite
    assert "101 Fälle" in ergebnisseite


def test_analyse_zeigt_alle_validierungsbefunde(ergebnisseite):
    for regel in ("V01", "V02", "V03", "V04", "V05", "V06", "V07", "V08"):
        assert regel in ergebnisseite


def test_beide_svgs_sind_eingebettet(ergebnisseite):
    """Inline, nicht als <img src> — die Seite muss für sich stehen."""
    assert ergebnisseite.count("<svg") == 2
    assert "<img" not in ergebnisseite
    assert "Prozesslandkarte" in ergebnisseite
    assert "Variantenvergleich" in ergebnisseite


def test_seite_verlinkt_zurueck_zur_startseite(ergebnisseite):
    assert "Neue Datei analysieren" in ergebnisseite


def test_analyse_schreibt_weiterhin_alle_dateien(ergebnisseite, output_dir):
    """Das bisherige Verhalten der Kommandozeile bleibt vollständig erhalten."""
    vorhanden = {p.name for p in output_dir.iterdir() if p.is_file()}
    assert ERWARTETE_DATEIEN <= vorhanden


def test_downloadliste_nennt_jede_datei(ergebnisseite, output_dir):
    for name in ERWARTETE_DATEIEN:
        assert f'href="/download/{name}"' in ergebnisseite


def test_relativer_pfad_wird_aufgeloest(basis):
    """Pfade ohne Laufwerksangabe zählen ab dem Projektordner."""
    status, seite, _ = hole(basis, analyse_url("tests/testdaten.csv"))
    assert status == 200
    assert "BESTANDEN" in seite


# --- Fehlerfälle -------------------------------------------------------------


def test_nicht_existierender_pfad_zeigt_fehlermeldung(basis):
    status, seite, _ = hole(basis, analyse_url("gibtsnicht.csv"))
    assert status == 200, "Ein Bedienfehler ist kein Serverfehler"
    assert "Traceback" not in seite
    assert "nicht lesbar" in seite
    assert "nicht gefunden" in seite
    assert "<form" in seite


def test_datei_ohne_pflichtspalten_zeigt_fehlermeldung(basis, tmp_path):
    log = tmp_path / "falsch.csv"
    log.write_text("spalte_a,spalte_b,spalte_c\n1,2,3\n", encoding="utf-8")
    status, seite, _ = hole(basis, analyse_url(str(log)))
    assert status == 200
    assert "Traceback" not in seite
    assert "Keine Spalte für die Rolle" in seite


def test_leerer_pfad_bittet_um_eingabe(basis):
    status, seite, _ = hole(basis, "/analyze")
    assert status == 200
    assert "Dateipfad angeben" in seite


def test_kein_traceback_bei_beliebigem_muell(basis, tmp_path):
    kaputt = tmp_path / "kaputt.csv"
    kaputt.write_bytes(b"\x00\x01\x02binaermuell")
    status, seite, _ = hole(basis, analyse_url(str(kaputt)))
    assert status == 200
    assert "Traceback" not in seite


def test_sonderzeichen_werden_maskiert(basis, tmp_path):
    """Ein Aktivitätsname mit < > & darf die Seite nicht zerbrechen."""
    log = tmp_path / "sonderzeichen.csv"
    log.write_text(
        "case_id,activity,timestamp\n"
        'X,"<script>alert(1)</script>",2024-03-01T08:00:00\n'
        "X,Freigabe & Co,2024-03-01T09:00:00\n",
        encoding="utf-8",
    )
    status, seite, _ = hole(basis, analyse_url(str(log)))
    assert status == 200
    assert "<script>alert(1)</script>" not in seite
    assert "&lt;script&gt;" in seite
    assert "Freigabe &amp; Co" in seite


# --- Downloads ---------------------------------------------------------------


def test_download_liefert_die_datei_byte_genau(basis, ergebnisseite, output_dir):
    status, inhalt, header = hole_bytes(basis, "/download/report.txt")
    assert status == 200
    assert "attachment" in header["Content-Disposition"]
    assert 'filename="report.txt"' in header["Content-Disposition"]
    assert inhalt == (output_dir / "report.txt").read_bytes()
    assert int(header["Content-Length"]) == len(inhalt)


def test_download_liefert_auch_binaernahe_dateien(basis, ergebnisseite, output_dir):
    status, inhalt, _header = hole_bytes(basis, "/download/prozesslandkarte.svg")
    assert status == 200
    assert inhalt == (output_dir / "prozesslandkarte.svg").read_bytes()


@pytest.mark.parametrize(
    "name, content_type",
    [
        ("report.txt", "text/plain"),
        ("cases.csv", "text/csv"),
        ("prozesslandkarte.svg", "image/svg+xml"),
    ],
)
def test_download_setzt_den_content_type(basis, ergebnisseite, name, content_type):
    status, _inhalt, header = hole(basis, f"/download/{name}")
    assert status == 200
    assert content_type in header["Content-Type"]


@pytest.mark.parametrize(
    "angriff",
    [
        "/download/../requirements.txt",
        "/download/../../windows/win.ini",
        "/download/..%2Frequirements.txt",
        "/download/%2e%2e%2fREADME.md",
        "/download/..\\requirements.txt",
        "/download/",
        "/download/.gitignore",
    ],
)
def test_pfadausbruch_wird_abgelehnt(server, ergebnisseite, angriff):
    """Weder Pfadtrenner noch kodierte Varianten dürfen aus output/ herausführen."""
    status, koerper = hole_roh(server.server_address[1], angriff)
    assert status in (403, 404), f"{angriff} wurde nicht abgewiesen"
    assert "requirements" not in koerper.lower() or "Unzulässig" in koerper
    assert "[pytest]" not in koerper


def test_unbekannte_datei_ergibt_404(basis, ergebnisseite):
    status, seite, _ = hole(basis, "/download/geheim.txt")
    assert status == 404
    assert "nicht gefunden" in seite


def test_download_nur_aus_dem_ausgabeordner(server, ergebnisseite, output_dir):
    """Nur was wirklich in output/ liegt, ist abrufbar — Whitelist statt Filter."""
    vorhanden = {p.name for p in output_dir.iterdir() if p.is_file()}
    status, _ = hole_roh(server.server_address[1], "/download/report.txt")
    assert status == 200 and "report.txt" in vorhanden
    status, _ = hole_roh(server.server_address[1], "/download/main.py")
    assert status == 404 and "main.py" not in vorhanden


# --- Serverstart -------------------------------------------------------------


def test_belegter_port_meldet_klartext(server, capsys):
    """Zweiter Start auf demselben Port: verständliche Meldung, kein Traceback."""
    port = server.server_address[1]
    code = main(["--port", str(port), "--no-browser"])
    ausgabe = capsys.readouterr()
    assert code == 1
    assert "bereits belegt" in ausgabe.err
    assert f"--port {port + 1}" in ausgabe.err
    assert "Traceback" not in ausgabe.err


def test_freier_port_wird_uebernommen(tmp_path):
    instanz = create_server(port=0, output_dir=tmp_path, quiet=True)
    try:
        assert instanz.server_address[1] > 0
        assert instanz.output_dir == tmp_path
    finally:
        instanz.server_close()


def test_standardport_ist_gesetzt():
    assert DEFAULT_PORT == 8420
