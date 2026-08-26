"""Visueller Report: Prozesslandkarte und Variantenvergleich.

Zwei Bilder:

* **Prozesslandkarte** — der Directly-Follows-Graph als Prozessbild. Kantendicke
  proportional zur Häufigkeit, Beschriftung mit Anzahl und Ø-Wartezeit,
  Ampelfarbe nach der Wartezeit-Logik aus :mod:`src.anomalies`.
* **Variantenvergleich** — der Happy Path und die drei nächsthäufigsten
  Varianten nebeneinander, mit hervorgehobenen Zusatzschritten und einem
  Vermerk, welche Schritte des Happy Path fehlen.

Dieses Modul entscheidet nur, *was* gezeichnet wird: es baut das neutrale Modell
aus :mod:`src.graphmodel`. Das *Wie* liegt in :mod:`src.dotexport` (DOT-Quelle)
und :mod:`src.svgexport` (fertiges Bild).

Geschrieben werden immer beide Dateien — ``.svg`` zum Ansehen, ``.dot`` als
offenes Austauschformat für jedes Graphviz-Werkzeug. Beide entstehen ohne
externe Abhängigkeit; weder das Python-Paket ``graphviz`` noch das
Systemprogramm ``dot`` werden benötigt.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Mapping, Sequence

from .anomalies import TransitionWaitingStats, overall_waiting_median
from .discovery import Transition, Variant, end_activities, start_activities
from .dotexport import to_dot
from .graphmodel import Cluster, Edge, Graph, Legend, LegendEntry, Node
from .metrics import format_duration
from .svgexport import to_svg

if TYPE_CHECKING:  # pragma: no cover
    from .main import Analysis


# --- Farben ----------------------------------------------------------------

AMPEL_FARBEN: dict[str, str] = {
    "gruen": "#2e7d32",
    "gelb": "#f9a825",
    "rot": "#c62828",
    "grau": "#9e9e9e",
}
AMPEL_BEDEUTUNG: dict[str, str] = {
    "gruen": "schneller als der Gesamtmedian",
    "gelb": "langsamer als der Gesamtmedian, aber ohne Ausreißer",
    "rot": "enthält mindestens einen Wartezeit-Ausreißer",
    "grau": "zu wenige Beobachtungen — nicht bewertbar",
}

FARBE_STARTKNOTEN = "#e3f2fd"  # hellblau gefüllt
FARBE_NORMALKNOTEN = "#ffffff"
FARBE_ZUSATZSCHRITT = "#ff9800"  # orange: Schritt, den der Happy Path nicht hat
FARBE_HAPPY_PATH = "#2e7d32"
FARBE_RAHMEN = "#455a64"

PENWIDTH_MIN = 1.0
PENWIDTH_MAX = 6.0


@dataclass(frozen=True)
class RenderErgebnis:
    """Die geschriebenen Dateien eines Graphen."""

    dot_path: Path
    image_path: Path

    @property
    def gerendert(self) -> bool:
        return self.image_path.is_file()


# --- Ampel und Kantenstärke -------------------------------------------------


def classify_edge(stats: TransitionWaitingStats, global_median: float | None) -> str:
    """Ordnet einer Kante ihre Ampelfarbe zu.

    Reihenfolge der Prüfung ist bewusst so gewählt:

    1. **grau** — unter ``min_observations``: die Kante wurde in Phase 2 gar nicht
       bewertet ("n. b."). Sie als unauffällig grün zu färben wäre eine Aussage,
       die die Daten nicht hergeben.
    2. **rot** — die Kante enthält mindestens einen Ausreißer über ihrer eigenen
       90.-Perzentil-Schwelle. Das schlägt jede Medianbetrachtung: eine Kante mit
       einem Extremfall ist auffällig, auch wenn sie im Mittel schnell läuft.
    3. **grün** — der Median der Kante liegt unter dem Median aller Wartezeiten.
    4. **gelb** — alles dazwischen.
    """
    if not stats.evaluated:
        return "grau"
    if stats.outliers:
        return "rot"
    if global_median is not None and stats.median < global_median:
        return "gruen"
    return "gelb"


def penwidth_for(count: int, max_count: int) -> float:
    """Kantendicke proportional zur Häufigkeit, normalisiert auf 1–6.

    Bezugsgröße ist die häufigste Kante: sie bekommt die volle Stärke, alle
    anderen ihren Anteil davon. Damit bleibt das Verhältnis der Dicken das
    Verhältnis der Häufigkeiten — bei einer Spreizung über Minimum und Maximum
    sähe die zweithäufigste Kante genauso dünn aus wie die seltenste.
    """
    if max_count <= 0:
        return PENWIDTH_MIN
    anteil = count / max_count
    return round(PENWIDTH_MIN + (PENWIDTH_MAX - PENWIDTH_MIN) * anteil, 2)


def edge_label(count: int, mean_seconds: float) -> str:
    """Kantenbeschriftung: Häufigkeit und durchschnittliche Wartezeit."""
    return f"{count} | ⌀ {format_duration(mean_seconds)}"


# --- Prozesslandkarte -------------------------------------------------------


def build_process_map(analysis: "Analysis", mit_legende: bool = True) -> Graph:
    """Baut die Prozesslandkarte als Graphmodell."""
    cases = analysis.ingest.cases
    global_median = overall_waiting_median(cases)
    stats_je_kante: dict[Transition, TransitionWaitingStats] = {
        stats.transition: stats for stats in analysis.waiting
    }
    starts = start_activities(cases)
    enden = end_activities(cases)

    graph = Graph(
        name="prozesslandkarte",
        title=_landkarten_titel(analysis, global_median),
        rankdir="LR",
    )

    for aktivitaet in sorted(_alle_aktivitaeten(cases)):
        graph.nodes.append(_aktivitaets_knoten(aktivitaet, starts, enden))

    max_count = max(analysis.dfg.values(), default=0)
    verwendete_ampeln: list[str] = []
    for (von, nach), anzahl in sorted(analysis.dfg.items(), key=lambda p: (-p[1], p[0])):
        stats = stats_je_kante[(von, nach)]
        ampel = classify_edge(stats, global_median)
        verwendete_ampeln.append(ampel)
        graph.edges.append(
            Edge(
                source=von,
                target=nach,
                label=edge_label(anzahl, stats.mean),
                color=AMPEL_FARBEN[ampel],
                penwidth=penwidth_for(anzahl, max_count),
            )
        )

    if mit_legende:
        graph.legend = _legende(verwendete_ampeln)
    return graph


def _landkarten_titel(analysis: "Analysis", global_median: float | None) -> str:
    median_text = format_duration(global_median) if global_median is not None else "—"
    return (
        f"Prozesslandkarte — {analysis.ingest.case_count} Fälle, "
        f"{analysis.ingest.valid_events} Events, {len(analysis.dfg)} Übergänge\n"
        f"Ampel bezogen auf den Gesamtmedian aller Wartezeiten: {median_text}"
    )


def _aktivitaets_knoten(aktivitaet: str, starts, enden) -> Node:
    """Start- und Endaktivitäten optisch markieren.

    Zwei getrennte Kanäle, weil eine Aktivität beides sein kann (im Testlog ist
    'Antrag eingegangen' Start von 13 Fällen und Ende von einem): die Füllfarbe
    markiert den Start, ein doppelter Rand das Ende.
    """
    zusatz: list[str] = []
    fill = FARBE_NORMALKNOTEN
    peripheries = 1

    if aktivitaet in starts:
        fill = FARBE_STARTKNOTEN
        zusatz.append(f"Start: {starts[aktivitaet]}")
    if aktivitaet in enden:
        peripheries = 2
        zusatz.append(f"Ende: {enden[aktivitaet]}")

    label = aktivitaet + (f"\n({', '.join(zusatz)})" if zusatz else "")
    return Node(
        node_id=aktivitaet,
        label=label,
        fill=fill,
        border=FARBE_RAHMEN,
        peripheries=peripheries,
    )


def _legende(verwendete_ampeln: Sequence[str]) -> Legend:
    """Kleine Legende — nur mit den Farben, die im Bild tatsächlich vorkommen."""
    legende = Legend(title="Legende")
    legende.entries.append(
        LegendEntry(
            key="legende_knoten",
            text=(
                "hellblau gefüllt = Startaktivität\n"
                "doppelter Rand = Endaktivität\n"
                "Kantendicke = Häufigkeit des Übergangs"
            ),
        )
    )
    for ampel in ("gruen", "gelb", "rot", "grau"):
        if ampel in verwendete_ampeln:
            legende.entries.append(
                LegendEntry(
                    key=f"legende_{ampel}",
                    text=f"{ampel.upper()}: {AMPEL_BEDEUTUNG[ampel]}",
                    color=AMPEL_FARBEN[ampel],
                )
            )
    return legende


def _alle_aktivitaeten(cases: Mapping[str, Sequence]) -> set[str]:
    return {event.activity for events in cases.values() for event in events}


# --- Variantenvergleich -----------------------------------------------------


def build_variant_comparison(analysis: "Analysis", anzahl: int = 3) -> Graph:
    """Happy Path und die ``anzahl`` nächsthäufigsten Varianten nebeneinander."""
    varianten = analysis.variants
    happy = varianten.happy_path

    graph = Graph(
        name="varianten_vergleich",
        title=_vergleichs_titel(analysis, anzahl),
        rankdir="TB",
    )

    if happy is None:
        graph.nodes.append(
            Node(node_id="leer", label="Keine Varianten vorhanden", shape="plaintext")
        )
        return graph

    graph.clusters.append(_variante_als_cluster(0, happy, varianten, happy.sequence))
    for position, variante in enumerate(varianten.variants[1 : anzahl + 1], start=1):
        graph.clusters.append(
            _variante_als_cluster(position, variante, varianten, happy.sequence)
        )
    return graph


def _vergleichs_titel(analysis: "Analysis", anzahl: int) -> str:
    varianten = analysis.variants
    gezeigt = min(anzahl + 1, varianten.variant_count)
    return (
        f"Variantenvergleich — Happy Path und die {gezeigt - 1} nächsthäufigsten "
        f"Abweichungen\n"
        f"{varianten.case_count} Fälle in {varianten.variant_count} Varianten; "
        f"gezeigt werden {gezeigt} davon"
    )


def _variante_als_cluster(
    index: int, variante: Variant, varianten, happy_sequence: tuple[str, ...]
) -> Cluster:
    """Baut eine Variante als eigenen Cluster mit linearer Schrittkette."""
    ist_happy = index == 0
    zusatzschritte = zusaetzliche_schritte(variante.sequence, happy_sequence)
    fehlende = fehlende_schritte(variante.sequence, happy_sequence)

    cluster = Cluster(
        cluster_id=f"cluster_variante_{index}",
        caption=_cluster_caption(index, variante, varianten, fehlende, ist_happy),
        color=FARBE_HAPPY_PATH if ist_happy else "#b0bec5",
        penwidth=2.0 if ist_happy else 1.0,
    )

    # Eigene Knoten-IDs je Position: eine Aktivität kann in derselben Variante
    # mehrfach vorkommen (C2/C9: Pruefung zweimal). Ohne positionsbezogene IDs
    # würde daraus eine Schleife statt einer linearen Kette.
    knoten_ids = [f"v{index}_{position}" for position in range(len(variante.sequence))]
    for knoten_id, aktivitaet in zip(knoten_ids, variante.sequence):
        ist_zusatz = aktivitaet in zusatzschritte
        cluster.nodes.append(
            Node(
                node_id=knoten_id,
                label=aktivitaet,
                fill=FARBE_ZUSATZSCHRITT if ist_zusatz else FARBE_NORMALKNOTEN,
                border=FARBE_ZUSATZSCHRITT if ist_zusatz else FARBE_RAHMEN,
                font_color="#ffffff" if ist_zusatz else "#263238",
                penwidth=2.0 if ist_zusatz else 1.0,
            )
        )
    for von, nach in zip(knoten_ids, knoten_ids[1:]):
        cluster.edges.append(Edge(source=von, target=nach))
    return cluster


# Wie viele Fall-IDs unter einer Variante genannt werden. Bei einem echten Log
# folgen dem Happy Path schnell mehrere hundert Fälle; eine vollständige Liste
# würde die Beschriftung tausende Pixel breit machen und das ganze Bild
# flachdrücken. Die komplette Zuordnung steht in variants.csv.
MAX_GENANNTE_FAELLE = 6


def _cluster_caption(
    index: int, variante: Variant, varianten, fehlende: list[str], ist_happy: bool
) -> str:
    anteil = varianten.share(variante) * 100
    kopf = "HAPPY PATH" if ist_happy else f"Abweichung {index}"
    faelle_wort = "Fall" if variante.count == 1 else "Fälle"
    zeilen = [
        f"{kopf} — {variante.count} {faelle_wort} ({anteil:.1f} %)".replace(".", ","),
        f"{faelle_wort}: {_fallliste(variante.cases)}",
    ]
    if fehlende:
        zeilen.append(f"fehlt: {', '.join(fehlende)}")
    return "\n".join(zeilen)


def _fallliste(cases: tuple[str, ...]) -> str:
    """Nennt die ersten Fälle und verweist auf den Rest."""
    if len(cases) <= MAX_GENANNTE_FAELLE:
        return ", ".join(cases)
    gezeigt = ", ".join(cases[:MAX_GENANNTE_FAELLE])
    return f"{gezeigt} … und {len(cases) - MAX_GENANNTE_FAELLE} weitere"


def zusaetzliche_schritte(
    sequence: tuple[str, ...], happy_sequence: tuple[str, ...]
) -> list[str]:
    """Schritte der Variante, die im Happy Path nicht vorkommen."""
    im_happy = set(happy_sequence)
    gesehen: list[str] = []
    for schritt in sequence:
        if schritt not in im_happy and schritt not in gesehen:
            gesehen.append(schritt)
    return gesehen


def fehlende_schritte(
    sequence: tuple[str, ...], happy_sequence: tuple[str, ...]
) -> list[str]:
    """Schritte des Happy Path, die in dieser Variante fehlen — in Happy-Path-Reihenfolge."""
    vorhanden = set(sequence)
    fehlend: list[str] = []
    for schritt in happy_sequence:
        if schritt not in vorhanden and schritt not in fehlend:
            fehlend.append(schritt)
    return fehlend


# --- Schreiben --------------------------------------------------------------


def render_graph(graph: Graph, output_dir: Path, basisname: str) -> RenderErgebnis:
    """Schreibt Bild und Quelle: ``<basisname>.svg`` und ``<basisname>.dot``.

    Beides entsteht in diesem Prozess — es gibt keinen externen Renderer, der
    fehlen könnte. Die ``.dot``-Datei bleibt als offenes Austauschformat dabei:
    wer Graphviz einsetzt, kann sie weiterverwenden.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    dot_path = output_dir / f"{basisname}.dot"
    svg_path = output_dir / f"{basisname}.svg"
    dot_path.write_text(to_dot(graph), encoding="utf-8")
    svg_path.write_text(to_svg(graph), encoding="utf-8")
    return RenderErgebnis(dot_path=dot_path, image_path=svg_path)


def write_visuals(
    output_dir: Path, analysis: "Analysis", varianten_anzahl: int = 3
) -> tuple[dict[str, Path], list[str]]:
    """Erzeugt beide Bilder und gibt Pfade sowie Warnungen zurück."""
    dateien: dict[str, Path] = {}
    for schluessel, graph in (
        ("prozesslandkarte", build_process_map(analysis)),
        ("varianten_vergleich", build_variant_comparison(analysis, anzahl=varianten_anzahl)),
    ):
        ergebnis = render_graph(graph, Path(output_dir), schluessel)
        dateien[schluessel] = ergebnis.image_path
        dateien[f"{schluessel}_dot"] = ergebnis.dot_path
    return dateien, []
