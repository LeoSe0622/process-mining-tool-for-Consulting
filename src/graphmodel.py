"""Ein neutrales Graphmodell — unabhängig vom Ausgabeformat.

:mod:`src.visualize` baut aus einer Analyse dieses Modell, :mod:`src.dotexport`
macht daraus DOT-Quelltext und :mod:`src.svgexport` ein fertiges SVG. Dadurch
gibt es genau eine Stelle, die entscheidet *was* gezeichnet wird, und zwei
Stellen, die entscheiden *wie* es aussieht.

Bewusst ohne externe Abhängigkeit: das Tool erzeugt seine Bilder selbst und
braucht dafür weder das Python-Paket ``graphviz`` noch das Systemprogramm ``dot``.
Labels enthalten echte Zeilenumbrüche (``\\n``); die Exporter kümmern sich um das
jeweils passende Escaping.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Node:
    """Ein Knoten — im Prozessbild eine Aktivität, im Vergleich ein Schritt."""

    node_id: str
    label: str
    fill: str = "#ffffff"
    border: str = "#455a64"
    font_color: str = "#263238"
    penwidth: float = 1.0
    peripheries: int = 1
    shape: str = "box"

    @property
    def lines(self) -> list[str]:
        return self.label.split("\n")


@dataclass(frozen=True)
class Edge:
    """Eine gerichtete Kante mit optionaler Beschriftung."""

    source: str
    target: str
    label: str = ""
    color: str = "#607d8b"
    penwidth: float = 1.0

    @property
    def is_self_loop(self) -> bool:
        return self.source == self.target


@dataclass
class Cluster:
    """Ein umrahmter Teilgraph mit Beschriftung unter dem Rahmen."""

    cluster_id: str
    caption: str = ""
    color: str = "#b0bec5"
    penwidth: float = 1.0
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)

    @property
    def caption_lines(self) -> list[str]:
        return [zeile for zeile in self.caption.split("\n") if zeile]


@dataclass(frozen=True)
class LegendEntry:
    """Ein Legendeneintrag; ``color=None`` ergibt einen reinen Textblock."""

    key: str
    text: str
    color: str | None = None


@dataclass
class Legend:
    title: str = "Legende"
    entries: list[LegendEntry] = field(default_factory=list)


@dataclass
class Graph:
    """Der komplette Graph: entweder freie Knoten/Kanten oder Cluster."""

    name: str
    title: str = ""
    rankdir: str = "LR"
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    clusters: list[Cluster] = field(default_factory=list)
    legend: Legend | None = None

    @property
    def title_lines(self) -> list[str]:
        return [zeile for zeile in self.title.split("\n") if zeile]

    def all_nodes(self) -> list[Node]:
        knoten = list(self.nodes)
        for cluster in self.clusters:
            knoten.extend(cluster.nodes)
        return knoten

    def all_edges(self) -> list[Edge]:
        kanten = list(self.edges)
        for cluster in self.clusters:
            kanten.extend(cluster.edges)
        return kanten

    def node_by_id(self, node_id: str) -> Node | None:
        for knoten in self.all_nodes():
            if knoten.node_id == node_id:
                return knoten
        return None
