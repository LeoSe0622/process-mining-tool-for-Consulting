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
from html.parser import HTMLParser
from pathlib import Path

import pytest

from src.webapp import (
    DEFAULT_PORT,
    ERLAUBTE_ENDUNGEN,
    MAX_UPLOAD_BYTES,
    create_server,
    main,
    serve_in_thread,
    sicherer_dateiname,
)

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


# --- Drag & Drop: Hochladen --------------------------------------------------


def lade_hoch(basis: str, name: str, daten: bytes) -> tuple[int, str]:
    """Schickt einen Dateiinhalt an /upload — genau wie das Skript im Browser."""
    anfrage = urllib.request.Request(
        basis + "/upload?name=" + urllib.parse.quote(name),
        data=daten,
        headers={"Content-Type": "application/octet-stream"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(anfrage) as antwort:
            return antwort.status, antwort.read().decode("utf-8")
    except urllib.error.HTTPError as fehler:
        return fehler.code, fehler.read().decode("utf-8")


def test_startseite_bietet_die_ablageflaeche(basis):
    _status, seite, _ = hole(basis, "/")
    assert 'id="ablage"' in seite
    assert 'type="file"' in seite
    assert "Datei hierher ziehen" in seite
    assert "/upload?name=" in seite  # das Skript ist eingebettet


def test_ergebnisseite_bietet_die_ablageflaeche_ebenfalls(ergebnisseite):
    """Nach einer Analyse soll man direkt die nächste Datei hineinziehen können."""
    assert 'id="ablage"' in ergebnisseite


def test_hochladen_und_analysieren(basis, testdaten_pfad):
    inhalt = testdaten_pfad.read_bytes()
    status, pfad = lade_hoch(basis, "mein_log.csv", inhalt)
    assert status == 200

    abgelegt = Path(pfad)
    assert abgelegt.is_file()
    assert abgelegt.name == "mein_log.csv"
    assert abgelegt.read_bytes() == inhalt

    status, seite, _ = hole(basis, analyse_url(pfad))
    assert status == 200
    assert "BESTANDEN" in seite
    assert seite.count("<svg") == 2


def test_hochgeladene_datei_landet_im_ablageordner(basis, server, testdaten_pfad):
    _status, pfad = lade_hoch(basis, "irgendwo.csv", testdaten_pfad.read_bytes())
    assert Path(pfad).parent == server.upload_dir


def test_original_bleibt_unberuehrt(basis, testdaten_pfad):
    vorher = testdaten_pfad.read_bytes()
    lade_hoch(basis, "kopie.csv", vorher)
    assert testdaten_pfad.read_bytes() == vorher


@pytest.mark.parametrize("endung", sorted(ERLAUBTE_ENDUNGEN))
def test_erlaubte_endungen_werden_angenommen(basis, testdaten_pfad, endung):
    status, _pfad = lade_hoch(basis, f"log{endung}", testdaten_pfad.read_bytes())
    assert status == 200


@pytest.mark.parametrize("name", ["log.exe", "log.bat", "log.py", "log", "log.csv.exe"])
def test_fremde_dateitypen_werden_abgelehnt(basis, name):
    status, meldung = lade_hoch(basis, name, b"case_id,activity,timestamp\n")
    assert status == 415
    assert "nicht unterstützt" in meldung


def test_pfad_im_dateinamen_wird_abgeschnitten(basis, server, testdaten_pfad):
    """Ein mitgeschickter Pfad darf nicht aus dem Ablageordner herausführen."""
    status, pfad = lade_hoch(
        basis, "../../windows/system32/hosts.csv", testdaten_pfad.read_bytes()
    )
    assert status == 200
    abgelegt = Path(pfad)
    assert abgelegt.name == "hosts.csv"
    assert abgelegt.parent == server.upload_dir


def test_leere_datei_wird_abgelehnt(basis):
    status, meldung = lade_hoch(basis, "leer.csv", b"")
    assert status == 400
    assert "leer" in meldung


def test_zu_grosse_datei_wird_abgelehnt(basis):
    status, meldung = lade_hoch(basis, "riesig.csv", b"x" * (MAX_UPLOAD_BYTES + 1))
    assert status == 413
    assert "zu groß" in meldung
    assert "Pfadfeld" in meldung  # nennt den Ausweg


def test_unbekannte_post_adresse(basis):
    anfrage = urllib.request.Request(
        basis + "/gibtsnicht", data=b"x", method="POST"
    )
    try:
        urllib.request.urlopen(anfrage)
        gescheitert = False
    except urllib.error.HTTPError as fehler:
        gescheitert = fehler.code == 404
    assert gescheitert


def test_ablageordner_wird_beim_beenden_geraeumt(tmp_path, testdaten_pfad):
    instanz = create_server(port=0, output_dir=tmp_path, quiet=True)
    serve_in_thread(instanz)
    ordner = instanz.upload_dir
    basis_lokal = f"http://127.0.0.1:{instanz.server_address[1]}"
    lade_hoch(basis_lokal, "temporaer.csv", testdaten_pfad.read_bytes())
    assert (ordner / "temporaer.csv").is_file()

    instanz.shutdown()
    instanz.server_close()
    assert not ordner.exists(), "Der Ablageordner muss beim Beenden verschwinden"


# --- Markup ------------------------------------------------------------------


class TagPruefer(HTMLParser):
    """Zählt öffnende und schließende Tags, um Ungleichgewichte zu finden."""

    LEERE_TAGS = {"meta", "input", "br", "hr", "img", "link", "source", "path", "rect",
                  "circle", "polygon", "line", "text", "use", "stop", "g", "svg",
                  "polyline", "ellipse", "defs", "tspan"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stapel: list[str] = []
        self.fehler: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in self.LEERE_TAGS:
            self.stapel.append(tag)

    def handle_endtag(self, tag):
        if tag in self.LEERE_TAGS:
            return
        if not self.stapel:
            self.fehler.append(f"</{tag}> ohne öffnendes Tag")
        elif self.stapel[-1] != tag:
            self.fehler.append(f"</{tag}> schließt {self.stapel[-1]!r}")
            self.stapel.pop()
        else:
            self.stapel.pop()


@pytest.mark.parametrize("adresse", ["/", None])
def test_markup_ist_ausgeglichen(basis, ergebnisseite, adresse):
    seite = ergebnisseite if adresse is None else hole(basis, adresse)[1]
    pruefer = TagPruefer()
    pruefer.feed(seite)
    assert pruefer.fehler == [], f"Markup-Fehler: {pruefer.fehler[:3]}"
    assert pruefer.stapel == [], f"nicht geschlossen: {pruefer.stapel}"


def test_skript_und_markup_passen_zusammen(basis):
    """Die IDs im Skript müssen es im Markup wirklich geben."""
    _status, seite, _ = hole(basis, "/")
    for kennung in ("ablage", "dateiwahl"):
        assert f'id="{kennung}"' in seite
        assert f"getElementById('{kennung}')" in seite
    for klasse in ("zonetext", "zonehinweis"):
        assert f'class="{klasse}"' in seite
        assert f"querySelector('.{klasse}')" in seite


def test_seite_laedt_nichts_aus_dem_netz(basis, ergebnisseite):
    """Die Oberfläche muss offline funktionieren — keine externen Ressourcen."""
    for seite in (hole(basis, "/")[1], ergebnisseite):
        assert "http://" not in seite.replace("http://127.0.0.1", "").replace(
            "http://www.w3.org", ""
        )
        assert "https://" not in seite
        assert "<link" not in seite


# --- Namensprüfung (Einheitentests) ------------------------------------------


@pytest.mark.parametrize(
    "roh, erwartet",
    [
        ("log.csv", "log.csv"),
        ("Mein Log (2024).csv", "Mein Log (2024).csv"),
        ("C:\\Daten\\export.csv", "export.csv"),
        ("/home/leona/export.tsv", "export.tsv"),
        ("../../etc/passwd.csv", "passwd.csv"),
        ("übung.csv", "übung.csv"),
    ],
)
def test_sicherer_dateiname_akzeptiert(roh, erwartet):
    assert sicherer_dateiname(roh) == erwartet


@pytest.mark.parametrize(
    "roh",
    ["", "   ", "log.exe", "log", ".versteckt.csv", "..", "../..", "log.csv.js"],
)
def test_sicherer_dateiname_lehnt_ab(roh):
    assert sicherer_dateiname(roh) is None


def test_sicherer_dateiname_entfernt_steuerzeichen():
    name = sicherer_dateiname("log\x00\n;rm -rf.csv")
    assert name is not None
    assert "\x00" not in name and "\n" not in name and ";" not in name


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
