"""Graphmodell -> DOT-Quelltext.

DOT ist ein reines Textformat. Diese ~150 Zeilen ersetzen das Python-Paket
``graphviz`` vollständig: Es wurde ohnehin nur zum Zusammenbauen dieses Textes
und zum Aufruf des Systemprogramms ``dot`` benutzt.

Die erzeugte Datei ist gültiges DOT — wer Graphviz installiert hat, kann sie
jederzeit rendern (``dot -Tsvg datei.dot -o bild.svg``) oder in einen
Online-Viewer einfügen. Das Tool selbst braucht das nicht mehr: das SVG entsteht
in :mod:`src.svgexport`.
"""

from __future__ import annotations

import re

from .graphmodel import Cluster, Graph, Legend, Node

# Ein DOT-Bezeichner darf unquotiert bleiben, wenn er wie ein Wort aussieht oder
# eine Zahl ist. Alles andere wird zitiert — sonst zerbricht z. B. eine
# Aktivität mit Leerzeichen die Datei.
_EINFACHER_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ZAHL = re.compile(r"^-?(\.[0-9]+|[0-9]+(\.[0-9]*)?)$")

_SCHLUESSELWOERTER = {"graph", "digraph", "subgraph", "node", "edge", "strict"}


def quote_id(text: str) -> str:
    """Zitiert einen Bezeichner, wenn nötig."""
    if _EINFACHER_NAME.match(text) and text.lower() not in _SCHLUESSELWOERTER:
        return text
    if _ZAHL.match(text):
        return text
    return '"' + _escape(text) + '"'


def quote_value(value) -> str:
    """Zitiert einen Attributwert, wenn nötig."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return quote_id(str(value))


def _escape(text: str) -> str:
    """Maskiert Anführungszeichen und wandelt Zeilenumbrüche in DOT-Escapes."""
    return (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
    )


def _escape_links(text: str) -> str:
    """Wie :func:`_escape`, aber mit linksbündigen Zeilen (``\\l``).

    Für Titel und Beschriftungen mehrzeiliger Blöcke: zentrierte Fließtexte sind
    dort schlechter lesbar als linksbündige.
    """
    roh = text.replace("\\", "\\\\").replace('"', '\\"')
    zeilen = [zeile for zeile in roh.split("\n") if zeile]
    return "".join(f"{zeile}\\l" for zeile in zeilen)


def _attribute(paare: list[tuple[str, object]]) -> str:
    return " ".join(f"{name}={quote_value(wert)}" for name, wert in paare if wert is not None)


def _node_zeile(node: Node, einzug: str) -> str:
    paare: list[tuple[str, object]] = [("label", node.label)]
    if node.shape != "box":
        paare.append(("shape", node.shape))
    if node.fill != "#ffffff":
        paare.append(("fillcolor", node.fill))
    if node.border != "#455a64":
        paare.append(("color", node.border))
    if node.penwidth != 1.0:
        paare.append(("penwidth", node.penwidth))
    if node.peripheries != 1:
        paare.append(("peripheries", node.peripheries))
    if node.font_color != "#263238":
        paare.append(("fontcolor", node.font_color))
    return f"{einzug}{quote_id(node.node_id)} [{_attribute(paare)}]"


def _edge_zeile(edge, einzug: str) -> str:
    paare: list[tuple[str, object]] = []
    if edge.label:
        paare.append(("label", edge.label))
    paare.append(("color", edge.color))
    if edge.label:
        paare.append(("fontcolor", edge.color))
    paare.append(("penwidth", edge.penwidth))
    pfeil = f"{quote_id(edge.source)} -> {quote_id(edge.target)}"
    return f"{einzug}{pfeil} [{_attribute(paare)}]"


def _cluster_block(cluster: Cluster) -> list[str]:
    zeilen = [f"\tsubgraph {quote_id(cluster.cluster_id)} {{"]
    kopf = [
        ("label", None),
        ("labelloc", "b"),
        ("fontname", "Helvetica"),
        ("fontsize", 11),
        ("style", "rounded"),
        ("color", cluster.color),
        ("penwidth", cluster.penwidth),
    ]
    beschriftung = (
        f'label="{_escape_links(cluster.caption)}" ' if cluster.caption else ""
    )
    zeilen.append(f"\t\t{beschriftung}{_attribute(kopf)}")
    for node in cluster.nodes:
        zeilen.append(_node_zeile(node, "\t\t"))
    for edge in cluster.edges:
        zeilen.append(_edge_zeile(edge, "\t\t"))
    zeilen.append("\t}")
    return zeilen


def _legend_block(legend: Legend) -> list[str]:
    zeilen = ["\tsubgraph cluster_legende {"]
    zeilen.append(
        f'\t\tlabel={quote_value(legend.title)} labelloc=t fontname=Helvetica '
        f'fontsize=11 style=rounded color="#b0bec5"'
    )
    for eintrag in legend.entries:
        if eintrag.color is None:
            zeilen.append(
                f'\t\t{quote_id(eintrag.key)} [label="{_escape_links(eintrag.text)}" '
                f'shape=plaintext fontsize=10]'
            )
        else:
            zeilen.append(
                f"\t\t{quote_id(eintrag.key)} [label={quote_value(eintrag.text)} "
                f"shape=box style=filled fillcolor=white "
                f"color={quote_value(eintrag.color)} "
                f"fontcolor={quote_value(eintrag.color)} penwidth=3 fontsize=10]"
            )
    zeilen.append("\t}")
    return zeilen


def to_dot(graph: Graph) -> str:
    """Erzeugt den vollständigen DOT-Quelltext eines Graphen."""
    zeilen = [f"digraph {quote_id(graph.name)} {{"]

    graph_attribute = [
        ("bgcolor", "white"),
        ("fontname", "Helvetica"),
        ("fontsize", 16),
        ("labelloc", "t"),
        ("rankdir", graph.rankdir),
    ]
    beschriftung = f'label="{_escape_links(graph.title)}" ' if graph.title else ""
    zeilen.append(f"\tgraph [{beschriftung}{_attribute(graph_attribute)}]")
    zeilen.append(
        '\tnode [shape=box style="rounded,filled" fontname=Helvetica fontsize=11 '
        'fillcolor="#ffffff" color="#455a64"]'
    )
    zeilen.append("\tedge [fontname=Helvetica fontsize=9]")

    for node in graph.nodes:
        zeilen.append(_node_zeile(node, "\t"))
    for edge in graph.edges:
        zeilen.append(_edge_zeile(edge, "\t"))
    for cluster in graph.clusters:
        zeilen.extend(_cluster_block(cluster))
    if graph.legend is not None and graph.legend.entries:
        zeilen.extend(_legend_block(graph.legend))

    zeilen.append("}")
    return "\n".join(zeilen) + "\n"
