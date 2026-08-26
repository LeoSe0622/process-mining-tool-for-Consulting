"""Tests für visualize.py — Prozesslandkarte und Variantenvergleich.

Bilder lassen sich nicht sinnvoll pixelweise prüfen. Getestet wird deshalb
zweierlei:

* der **DOT-Quelltext** — Knoten, Kanten, Farben und Dicken sind darin als Text
  nachweisbar;
* das **SVG** — auf wohlgeformtes XML, korrekte Geometrie (keine überlappenden
  Knoten, alles innerhalb der Zeichenfläche) und die erwarteten Farben.

Beides läuft ohne jede externe Abhängigkeit: DOT und SVG entstehen im Tool selbst.

Sollwerte aus tests/testdaten_README.md.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

import pytest

from src.anomalies import find_waiting_time_outliers, overall_waiting_median
from src.dotexport import to_dot
from src.ingest import Event
from src.main import Analysis, AnalysisConfig, analyse
from src.metrics import format_duration
from src.svgexport import layout_layered, to_svg, umbrechen
from src.visualize import (
    AMPEL_FARBEN,
    FARBE_STARTKNOTEN,
    FARBE_ZUSATZSCHRITT,
    MAX_GENANNTE_FAELLE,
    _fallliste,
    build_process_map,
    build_variant_comparison,
    classify_edge,
    edge_label,
    fehlende_schritte,
    penwidth_for,
    render_graph,
    write_visuals,
    zusaetzliche_schritte,
)

ROT = AMPEL_FARBEN["rot"]
GRAU = AMPEL_FARBEN["grau"]
GRUEN = AMPEL_FARBEN["gruen"]
GELB = AMPEL_FARBEN["gelb"]
SVG_NS = "{http://www.w3.org/2000/svg}"


@pytest.fixture()
def analysis(testdaten_pfad) -> Analysis:
    return analyse(testdaten_pfad)


@pytest.fixture()
def landkarte(analysis) -> str:
    return to_dot(build_process_map(analysis))


@pytest.fixture()
def landkarte_svg(analysis) -> str:
    return to_svg(build_process_map(analysis))


@pytest.fixture()
def vergleich(analysis) -> str:
    return to_dot(build_variant_comparison(analysis))


@pytest.fixture()
def vergleich_svg(analysis) -> str:
    return to_svg(build_variant_comparison(analysis))


def kantenzeile(quelltext: str, von: str, nach: str) -> str:
    """Die DOT-Zeile einer bestimmten Kante."""
    def zitiert(name: str) -> str:
        return f'"{name}"' if " " in name else name

    muster = re.escape(f"{zitiert(von)} -> {zitiert(nach)}") + r"\s*\[[^\]]*\]"
    treffer = re.search(muster, quelltext)
    assert treffer, f"Kante {von} -> {nach} fehlt im DOT-Quelltext"
    return treffer.group(0)


# --- Ampel-Logik -------------------------------------------------------------


def test_gesamtmedian_der_wartezeiten(analysis):
    """29 Wartezeiten, Median ist der 15. Wert: 65.700 s = 18h 15m."""
    median = overall_waiting_median(analysis.ingest.cases)
    assert median == pytest.approx(65_700)
    assert format_duration(median) == "18h 15m"


def test_kante_mit_ausreisser_ist_rot(landkarte):
    """Antrag eingegangen → Pruefung enthält den C10-Ausreißer (7 Tage)."""
    zeile = kantenzeile(landkarte, "Antrag eingegangen", "Pruefung")
    assert f'color="{ROT}"' in zeile


def test_zweite_kante_mit_ausreisser_ist_rot(landkarte):
    """Pruefung → Genehmigung enthält den C9-Ausreißer (2d 20h)."""
    assert f'color="{ROT}"' in kantenzeile(landkarte, "Pruefung", "Genehmigung")


@pytest.mark.parametrize(
    "von, nach",
    [
        ("Antrag eingegangen", "Genehmigung"),
        ("Nachfrage", "Pruefung"),
        ("Pruefung", "Nachfrage"),
        ("Genehmigung", "Auszahlung"),
        ("Pruefung", "Pruefung"),
        ("Antrag eingegangen", "pruefung"),
        ("pruefung", "Genehmigung"),
    ],
)
def test_nicht_bewertbare_kanten_sind_grau(landkarte, von, nach):
    """Unter min_observations wird nicht bewertet, sondern grau markiert."""
    assert f'color="{GRAU}"' in kantenzeile(landkarte, von, nach)


def kantenzeilen(quelltext: str) -> list[str]:
    """Alle Zeilen, die eine Kante beschreiben (nicht Knoten, nicht Legende)."""
    return [zeile for zeile in quelltext.splitlines() if " -> " in zeile]


def test_genau_zwei_rote_und_sieben_graue_kanten(landkarte):
    zeilen = kantenzeilen(landkarte)
    assert len(zeilen) == 9
    farben = [
        farbe
        for farbe in (ROT, GRAU, GRUEN, GELB)
        for zeile in zeilen
        if f'color="{farbe}"' in zeile and "fontcolor" not in zeile.split("color=")[0]
    ]
    assert farben.count(ROT) == 2
    assert farben.count(GRAU) == 7
    assert farben.count(GRUEN) == 0  # in diesen Daten keine grüne Kante
    assert farben.count(GELB) == 0


def test_klassifikation_grau_schlaegt_alles(analysis):
    """Eine unbewertete Kante wird nie eingefärbt, auch wenn sie schnell ist."""
    stats = {s.transition: s for s in analysis.waiting}
    langsam = stats[("Antrag eingegangen", "Genehmigung")]
    assert not langsam.evaluated
    assert classify_edge(langsam, overall_waiting_median(analysis.ingest.cases)) == "grau"


def test_klassifikation_gruen_und_gelb_synthetisch():
    """Auf den Testdaten gibt es keine grüne/gelbe Kante — hier synthetisch geprüft.

    Sechs schnelle A→B (je 60 s) und sechs langsame C→D (je 100.000 s):
    der Gesamtmedian liegt dazwischen, keine Kante hat einen Ausreißer
    (alle Werte einer Kante sind gleich, also liegt keiner über dem Perzentil).
    """
    cases = {}
    for nummer in range(6):
        cases[f"schnell{nummer}"] = [
            _event(f"schnell{nummer}", "A", 0),
            _event(f"schnell{nummer}", "B", 60),
        ]
        cases[f"langsam{nummer}"] = [
            _event(f"langsam{nummer}", "C", 0),
            _event(f"langsam{nummer}", "D", 100_000),
        ]

    median = overall_waiting_median(cases)
    assert median == pytest.approx(50_030)
    stats = {s.transition: s for s in find_waiting_time_outliers(cases)}

    assert classify_edge(stats[("A", "B")], median) == "gruen"
    assert classify_edge(stats[("C", "D")], median) == "gelb"


def test_klassifikation_rot_schlaegt_gruen():
    """Eine im Mittel schnelle Kante mit einem Extremfall ist trotzdem rot."""
    cases = {}
    for nummer in range(9):
        cases[f"c{nummer}"] = [_event(f"c{nummer}", "A", 0), _event(f"c{nummer}", "B", 60)]
    cases["ausreisser"] = [
        _event("ausreisser", "A", 0),
        _event("ausreisser", "B", 500_000),
    ]
    stats = {s.transition: s for s in find_waiting_time_outliers(cases)}
    median = overall_waiting_median(cases)
    ab = stats[("A", "B")]
    assert ab.median < median or ab.median == pytest.approx(60)
    assert ab.outliers
    assert classify_edge(ab, median) == "rot"


# --- Kantendicke und Beschriftung -------------------------------------------


@pytest.mark.parametrize(
    "anzahl, maximum, erwartet",
    [(10, 10, 6.0), (5, 10, 3.5), (1, 10, 1.5), (1, 1, 6.0), (0, 0, 1.0)],
)
def test_penwidth_proportional(anzahl, maximum, erwartet):
    assert penwidth_for(anzahl, maximum) == pytest.approx(erwartet)


def test_penwidth_bleibt_im_bereich(analysis):
    maximum = max(analysis.dfg.values())
    for anzahl in analysis.dfg.values():
        assert 1.0 <= penwidth_for(anzahl, maximum) <= 6.0


def test_haeufigste_kante_ist_am_dicksten(landkarte):
    assert "penwidth=6.0" in kantenzeile(landkarte, "Pruefung", "Genehmigung")
    assert "penwidth=5.5" in kantenzeile(landkarte, "Antrag eingegangen", "Pruefung")
    assert "penwidth=1.5" in kantenzeile(landkarte, "Genehmigung", "Auszahlung")


def test_kantenbeschriftung_zeigt_anzahl_und_durchschnitt(landkarte):
    zeile = kantenzeile(landkarte, "Pruefung", "Genehmigung")
    assert "10 | ⌀ 1d 5h 27m" in zeile


def test_edge_label_format():
    assert edge_label(10, 86_400) == "10 | ⌀ 1d 0h 0m"
    assert edge_label(1, 90) == "1 | ⌀ 1m 30s"


# --- Knoten ------------------------------------------------------------------


def test_alle_aktivitaeten_sind_knoten(landkarte):
    for aktivitaet in (
        "Antrag eingegangen", "Pruefung", "pruefung", "Genehmigung",
        "Auszahlung", "Nachfrage",
    ):
        assert aktivitaet in landkarte


def test_gross_kleinschreibung_bleibt_getrennt(landkarte):
    """'Pruefung' und 'pruefung' sind zwei Knoten — das macht V07 sichtbar."""
    assert re.search(r"^\tPruefung \[", landkarte, re.MULTILINE)
    assert re.search(r"^\tpruefung \[", landkarte, re.MULTILINE)


def test_startaktivitaet_ist_markiert(landkarte):
    zeile = next(z for z in landkarte.splitlines() if z.strip().startswith('"Antrag eingegangen" ['))
    assert f'fillcolor="{FARBE_STARTKNOTEN}"' in zeile
    assert "Start: 13" in zeile


def test_endaktivitaet_ist_markiert(landkarte):
    zeile = next(z for z in landkarte.splitlines() if z.strip().startswith("Genehmigung ["))
    assert "peripheries=2" in zeile
    assert "Ende: 12" in zeile


def test_start_und_ende_zugleich_wird_doppelt_markiert(landkarte):
    """'Antrag eingegangen' ist Start von 13 Fällen und Ende von einem (C5)."""
    zeile = next(z for z in landkarte.splitlines() if z.strip().startswith('"Antrag eingegangen" ['))
    assert f'fillcolor="{FARBE_STARTKNOTEN}"' in zeile
    assert "peripheries=2" in zeile
    assert "Start: 13, Ende: 1" in zeile


def test_titel_nennt_kennzahlen_und_bezugsmedian(landkarte):
    assert "14 Fälle, 43 Events, 9 Übergänge" in landkarte
    assert "Gesamtmedian aller Wartezeiten: 18h 15m" in landkarte


def test_legende_zeigt_nur_verwendete_farben(landkarte):
    assert "cluster_legende" in landkarte
    assert "legende_rot" in landkarte
    assert "legende_grau" in landkarte
    assert "legende_gruen" not in landkarte  # kommt in diesen Daten nicht vor
    assert "legende_gelb" not in landkarte


def test_legende_abschaltbar(analysis):
    assert "cluster_legende" not in to_dot(build_process_map(analysis, mit_legende=False))


# --- Variantenvergleich ------------------------------------------------------


def test_vier_cluster_happy_path_plus_drei(vergleich):
    for index in range(4):
        assert f"cluster_variante_{index}" in vergleich
    assert "cluster_variante_4" not in vergleich


def test_happy_path_cluster(vergleich):
    assert "HAPPY PATH — 5 Fälle (35,7 %)" in vergleich
    assert "Fälle: C3, C6, C7, C10, C11" in vergleich


def test_happy_path_ist_lineare_kette(vergleich):
    assert 'v0_0 [label="Antrag eingegangen"' in vergleich
    assert "v0_1 [label=Pruefung" in vergleich
    assert "v0_2 [label=Genehmigung" in vergleich
    assert "v0_0 -> v0_1" in vergleich
    assert "v0_1 -> v0_2" in vergleich


def test_fehlender_schritt_wird_vermerkt(vergleich):
    """Abweichung 1 (A → G) lässt die Pruefung aus."""
    assert "Abweichung 1 — 2 Fälle (14,3 %)" in vergleich
    assert "fehlt: Pruefung" in vergleich


def test_zusatzschritt_wird_orange_hervorgehoben(vergleich):
    """Abweichung 2 enthält 'Nachfrage', die es im Happy Path nicht gibt."""
    zeile = next(z for z in vergleich.splitlines() if "label=Nachfrage" in z)
    assert f'fillcolor="{FARBE_ZUSATZSCHRITT}"' in zeile


def test_nur_der_zusatzschritt_ist_hervorgehoben(vergleich):
    assert vergleich.count(f'fillcolor="{FARBE_ZUSATZSCHRITT}"') == 1


def test_wiederholte_aktivitaet_bleibt_lineare_kette(vergleich):
    """Abweichung 2 hat Pruefung zweimal — ohne Positions-IDs würde daraus eine Schleife."""
    assert "v2_1 [label=Pruefung" in vergleich
    assert "v2_3 [label=Pruefung" in vergleich
    assert "v2_2 -> v2_3" in vergleich


def test_mehrere_fehlende_schritte(vergleich):
    """Abweichung 3 (nur 'Antrag eingegangen') lässt zwei Schritte aus."""
    assert "fehlt: Pruefung, Genehmigung" in vergleich


def test_singular_bei_einem_fall(vergleich):
    assert "Abweichung 3 — 1 Fall (7,1 %)" in vergleich
    assert "1 Fälle" not in vergleich


def test_anzahl_der_abweichungen_ist_einstellbar(analysis):
    quelltext = to_dot(build_variant_comparison(analysis, anzahl=1))
    assert "cluster_variante_1" in quelltext
    assert "cluster_variante_2" not in quelltext


@pytest.mark.parametrize(
    "folge, happy, zusatz, fehlt",
    [
        (("A", "B", "C"), ("A", "B", "C"), [], []),
        (("A", "C"), ("A", "B", "C"), [], ["B"]),
        (("A", "X", "B"), ("A", "B"), ["X"], []),
        (("X",), ("A", "B"), ["X"], ["A", "B"]),
        (("A", "B", "A"), ("A", "B"), [], []),
    ],
)
def test_schrittvergleich(folge, happy, zusatz, fehlt):
    assert zusaetzliche_schritte(folge, happy) == zusatz
    assert fehlende_schritte(folge, happy) == fehlt


def test_leeres_log_erzeugt_gueltigen_graphen(tmp_path):
    log = tmp_path / "leer.csv"
    log.write_text("case_id,activity,timestamp\n", encoding="utf-8")
    ergebnis = analyse(log)
    assert "Keine Varianten vorhanden" in to_dot(build_variant_comparison(ergebnis))
    assert "digraph" in to_dot(build_process_map(ergebnis))
    # Auch ohne Daten muss ein gültiges Bild entstehen, kein Absturz
    ET.fromstring(to_svg(build_variant_comparison(ergebnis)))
    ET.fromstring(to_svg(build_process_map(ergebnis)))


# --- SVG: Struktur und Geometrie ---------------------------------------------


def test_svg_ist_wohlgeformtes_xml(landkarte_svg, vergleich_svg):
    for quelltext in (landkarte_svg, vergleich_svg):
        wurzel = ET.fromstring(quelltext)
        assert wurzel.tag == f"{SVG_NS}svg"
        assert float(wurzel.get("width")) > 0
        assert float(wurzel.get("height")) > 0


def test_svg_hat_einen_pfad_je_kante(analysis, landkarte_svg):
    """Neun DFG-Kanten müssen neun gezeichnete Linien ergeben."""
    wurzel = ET.fromstring(landkarte_svg)
    pfade = [p for p in wurzel.iter(f"{SVG_NS}path")]
    assert len(pfade) == len(analysis.dfg) == 9


def test_svg_enthaelt_die_ampelfarben(landkarte_svg):
    assert landkarte_svg.count(f'stroke="{ROT}"') == 2
    assert landkarte_svg.count(f'stroke="{GRAU}"') == 7


def test_svg_zeigt_alle_aktivitaeten_und_beschriftungen(landkarte_svg):
    for text in ("Antrag eingegangen", "Pruefung", "pruefung", "Genehmigung",
                 "Auszahlung", "Nachfrage", "10 | ⌀ 1d 5h 27m"):
        assert f">{text}<" in landkarte_svg


def test_knoten_ueberlappen_sich_nicht(analysis):
    """Das Layout muss kollisionsfrei sein — sonst ist das Bild unlesbar."""
    graph = build_process_map(analysis)
    platziert = list(layout_layered(graph.nodes, graph.edges).values())
    for index, a in enumerate(platziert):
        for b in platziert[index + 1 :]:
            ueberlappt = (
                a.left < b.right and b.left < a.right
                and a.top < b.bottom and b.top < a.bottom
            )
            assert not ueberlappt, f"{a.node.node_id} überlappt {b.node.node_id}"


def test_selbstschleife_bekommt_kopfraum(analysis):
    """Die Schleife an 'Pruefung' wird oberhalb gezeichnet und braucht Platz.

    Ohne reservierten Kopfraum liefe der Bogen mitten durch den Knoten, der in
    derselben Spalte darüber steht ('pruefung').
    """
    graph = build_process_map(analysis)
    platziert = layout_layered(graph.nodes, graph.edges)
    schleife = platziert["Pruefung"]
    darueber = platziert["pruefung"]
    bogen_oberkante = schleife.top - 42
    assert darueber.bottom < bogen_oberkante, "Selbstschleife kollidiert mit dem Knoten darüber"


def test_alles_liegt_innerhalb_der_zeichenflaeche(landkarte_svg):
    wurzel = ET.fromstring(landkarte_svg)
    breite, hoehe = float(wurzel.get("width")), float(wurzel.get("height"))
    for gruppe in wurzel.iter(f"{SVG_NS}g"):
        treffer = re.match(
            r"translate\(([-\d.]+),\s*([-\d.]+)\)", gruppe.get("transform", "")
        )
        assert treffer, "Gruppe ohne verständliche Verschiebung"
        dx, dy = float(treffer.group(1)), float(treffer.group(2))
        for rect in gruppe.iter(f"{SVG_NS}rect"):
            x = float(rect.get("x", 0)) + dx
            y = float(rect.get("y", 0)) + dy
            assert -1 <= x <= breite, f"Rechteck links/rechts außerhalb: x={x}"
            assert -1 <= y <= hoehe, f"Rechteck oben/unten außerhalb: y={y}"
            assert x + float(rect.get("width")) <= breite + 1
            assert y + float(rect.get("height")) <= hoehe + 1


def test_vergleichs_svg_hat_vier_cluster_rahmen(vergleich_svg):
    wurzel = ET.fromstring(vergleich_svg)
    rahmen = [
        r for r in wurzel.iter(f"{SVG_NS}rect")
        if r.get("rx") == "9.0" and r.get("stroke") in ("#2e7d32", "#b0bec5")
    ]
    assert len(rahmen) == 4


def test_vergleichs_svg_zeigt_zusatzschritt_orange(vergleich_svg):
    assert f'fill="{FARBE_ZUSATZSCHRITT}"' in vergleich_svg
    assert ">Nachfrage<" in vergleich_svg


def test_vergleichs_svg_zeigt_fehlende_schritte(vergleich_svg):
    assert ">fehlt: Pruefung<" in vergleich_svg
    assert ">fehlt: Pruefung, Genehmigung<" in vergleich_svg


def test_svg_maskiert_sonderzeichen(analysis):
    """Ein Aktivitätsname mit &, < oder > darf das XML nicht zerbrechen."""
    from src.graphmodel import Graph, Node

    graph = Graph(name="test", title="A & B <c>")
    graph.nodes.append(Node(node_id="x", label='Pruefung & "Freigabe" <intern>'))
    quelltext = to_svg(graph)
    ET.fromstring(quelltext)  # muss parsebar bleiben
    assert "&amp;" in quelltext and "&lt;" in quelltext


# --- Seitenverhältnis bei großen Logs ----------------------------------------


def _grosses_log(tmp_path, faelle: int = 300) -> Path:
    """Ein Log in realistischer Größe — viele Fälle auf wenige Varianten verteilt."""
    zeilen = ["case_id,activity,timestamp"]
    start = datetime(2024, 1, 2, 8, 0)
    for nummer in range(faelle):
        zeitpunkt = start + timedelta(hours=nummer * 3)
        folge = ["Antrag eingegangen", "Pruefung", "Genehmigung"]
        if nummer % 7 == 0:
            folge = ["Antrag eingegangen", "Pruefung", "Nachfrage", "Pruefung", "Genehmigung"]
        elif nummer % 11 == 0:
            folge = ["Antrag eingegangen", "Ablehnung"]
        for aktivitaet in folge:
            zeilen.append(f"K{nummer:04d},{aktivitaet},{zeitpunkt:%Y-%m-%dT%H:%M:%S}")
            zeitpunkt += timedelta(hours=5)
    pfad = tmp_path / "gross.csv"
    pfad.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    return pfad


def test_variantenbild_bleibt_bei_vielen_faellen_lesbar(tmp_path):
    """Regression: die Fallliste in der Beschriftung zog das Bild in die Breite.

    Bei 300 Fällen nannte die Beschriftung des Happy Path jede einzelne Fall-ID.
    Diese eine Zeile wurde tausende Pixel breit, bestimmte die Spaltenbreite und
    drückte das eingepasste Bild auf einen Strich zusammen (Seitenverhältnis 21:1).
    """
    ergebnis = analyse(_grosses_log(tmp_path))
    quelltext = to_svg(build_variant_comparison(ergebnis))
    wurzel = ET.fromstring(quelltext)
    breite, hoehe = float(wurzel.get("width")), float(wurzel.get("height"))

    assert breite / hoehe < 4.0, (
        f"Bild ist {breite:.0f}x{hoehe:.0f} — zu flach zum Lesen"
    )
    assert breite < 2500, f"Bild ist mit {breite:.0f}px unnötig breit"


def test_lange_falllisten_werden_gekuerzt(tmp_path):
    ergebnis = analyse(_grosses_log(tmp_path))
    quelltext = to_svg(build_variant_comparison(ergebnis))
    assert "weitere" in quelltext
    # Keine einzelne Textzeile darf ausufern
    for treffer in re.findall(r">([^<]{40,})<", quelltext):
        assert len(treffer) < 200, f"zu lange Textzeile: {treffer[:80]}…"


def test_prozesslandkarte_bleibt_bei_vielen_faellen_lesbar(tmp_path):
    ergebnis = analyse(_grosses_log(tmp_path))
    wurzel = ET.fromstring(to_svg(build_process_map(ergebnis)))
    breite, hoehe = float(wurzel.get("width")), float(wurzel.get("height"))
    assert breite / hoehe < 4.0


@pytest.mark.parametrize(
    "anzahl, erwartet_enthaelt",
    [
        (3, "C1, C2, C3"),
        (6, "C6"),
        (7, "und 1 weitere"),
        (200, "und 194 weitere"),
    ],
)
def test_fallliste_wird_gekuerzt(anzahl, erwartet_enthaelt):
    faelle = tuple(f"C{nummer}" for nummer in range(1, anzahl + 1))
    assert erwartet_enthaelt in _fallliste(faelle)


def test_fallliste_nennt_hoechstens_sechs_ids():
    text = _fallliste(tuple(f"C{nummer}" for nummer in range(50)))
    assert text.count(",") <= MAX_GENANNTE_FAELLE  # 5 Trenner + evtl. einer im Rest


@pytest.mark.parametrize(
    "text, max_breite, mindestens",
    [
        ("kurz", 500.0, 1),
        ("ein ziemlich langer Text der umgebrochen werden muss", 60.0, 4),
        ("Fälle: A, B, C, D, E, F, G, H, I, J, K, L", 80.0, 3),
    ],
)
def test_umbrechen(text, max_breite, mindestens):
    zeilen = umbrechen(text, max_breite)
    assert len(zeilen) >= mindestens
    assert " ".join(zeilen) == text  # es geht nichts verloren


def test_umbrechen_laesst_kurzen_text_unangetastet():
    assert umbrechen("kurz", 500.0) == ["kurz"]


# --- Schreiben ---------------------------------------------------------------


def test_render_graph_schreibt_bild_und_quelle(analysis, tmp_path):
    ergebnis = render_graph(build_process_map(analysis), tmp_path, "karte")
    assert ergebnis.dot_path.is_file() and ergebnis.image_path.is_file()
    assert ergebnis.gerendert
    assert "digraph prozesslandkarte" in ergebnis.dot_path.read_text(encoding="utf-8")
    assert ergebnis.image_path.read_text(encoding="utf-8").startswith("<svg")


def test_write_visuals_erzeugt_beide_bilder_und_quellen(analysis, tmp_path):
    dateien, warnungen = write_visuals(tmp_path, analysis)
    assert warnungen == []
    for schluessel in (
        "prozesslandkarte", "prozesslandkarte_dot",
        "varianten_vergleich", "varianten_vergleich_dot",
    ):
        assert dateien[schluessel].is_file()
    assert dateien["prozesslandkarte"].suffix == ".svg"


def test_ausgabe_ist_reproduzierbar(analysis):
    assert to_dot(build_process_map(analysis)) == to_dot(build_process_map(analysis))
    assert to_svg(build_process_map(analysis)) == to_svg(build_process_map(analysis))
    assert to_svg(build_variant_comparison(analysis)) == to_svg(
        build_variant_comparison(analysis)
    )


def test_kantenzahl_entspricht_dem_dfg(analysis, landkarte):
    """Jede DFG-Kante muss genau einmal im Bild auftauchen."""
    assert landkarte.count(" -> ") == len(analysis.dfg)


def test_beobachtungen_entsprechen_den_dfg_haeufigkeiten(analysis):
    """Invariante: jede Kantenhäufigkeit ist genau die Zahl ihrer Wartezeiten."""
    stats = {s.transition: s.observations for s in analysis.waiting}
    assert stats == dict(analysis.dfg)


def _event(case_id: str, activity: str, sekunden: int) -> Event:
    return Event(
        case_id=case_id,
        activity=activity,
        timestamp=datetime(2024, 1, 1) + timedelta(seconds=sekunden),
        line_no=2,
    )
