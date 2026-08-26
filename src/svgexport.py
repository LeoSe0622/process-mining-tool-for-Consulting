"""Graphmodell -> fertiges SVG, ohne Graphviz.

Das Systemprogramm ``dot`` übernimmt normalerweise zwei Aufgaben: es *rechnet*
ein Layout (welcher Knoten steht wo) und *zeichnet* es. Beides steht hier.

**Layout** — ein Schichtenlayout, wie es für Prozessbilder üblich ist:

1. Rückwärtskanten finden (Tiefensuche): eine Kante, die auf einen Knoten zeigt,
   der gerade noch auf dem Suchstapel liegt, schließt einen Kreis. Im Prozess
   ist das eine Schleife — ``Nachfrage → Pruefung`` etwa.
2. Ränge über den längsten Weg vergeben, nur über Vorwärtskanten. Ein Knoten
   steht damit immer rechts von allem, was ihm vorausgehen kann.
3. Reihenfolge innerhalb eines Rangs über das Baryzentrum der Nachbarn glätten,
   damit sich möglichst wenige Kanten kreuzen.
4. Koordinaten vergeben, Kanten als Bézierkurven führen.

**Zeichnen** — SVG ist Text: Rechtecke, Pfade, Beschriftungen. Das Ergebnis ist
eine einzelne Datei ohne externe Verweise, die jeder Browser öffnet.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field

from .graphmodel import Cluster, Edge, Graph, Legend, Node

# --- Maße --------------------------------------------------------------------

FONT = "Helvetica, Arial, sans-serif"
FONT_SIZE = 11.0
TITLE_FONT_SIZE = 15.0
SUBTITLE_FONT_SIZE = 12.0
EDGE_FONT_SIZE = 9.0
CAPTION_FONT_SIZE = 10.5

# Mittlere Zeichenbreite als Anteil der Schriftgröße. Helvetica liegt je nach
# Text zwischen 0,50 und 0,60 em; leicht großzügig gerechnet, damit Beschriftungen
# nie aus ihrem Kasten laufen.
CHAR_WIDTH = 0.60

LINE_HEIGHT = 15.0
NODE_PAD_X = 14.0
NODE_PAD_Y = 9.0
NODE_MIN_WIDTH = 86.0
NODE_RADIUS = 7.0

RANK_GAP = 96.0
ROW_GAP = 28.0
MARGIN = 26.0
CLUSTER_PAD = 16.0
CLUSTER_GAP = 46.0

ARROW_LENGTH = 9.0
ARROW_WIDTH = 6.5


def text_width(text: str, font_size: float = FONT_SIZE) -> float:
    return len(text) * font_size * CHAR_WIDTH


@dataclass
class Placed:
    """Ein platzierter Knoten mit seinem Kasten."""

    node: Node
    x: float = 0.0
    y: float = 0.0
    width: float = NODE_MIN_WIDTH
    height: float = 34.0
    rank: int = 0
    order: int = 0

    @property
    def left(self) -> float:
        return self.x

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def top(self) -> float:
        return self.y

    @property
    def bottom(self) -> float:
        return self.y + self.height

    @property
    def cx(self) -> float:
        return self.x + self.width / 2

    @property
    def cy(self) -> float:
        return self.y + self.height / 2


MAX_CAPTION_WIDTH = 260.0


def umbrechen(text: str, max_breite: float, font_size: float = CAPTION_FONT_SIZE) -> list[str]:
    """Bricht eine Beschriftungszeile an Wortgrenzen um.

    Ohne Umbruch bestimmt die längste Beschriftung die Spaltenbreite — eine
    einzige lange Zeile zöge das ganze Bild in die Breite, bis der Inhalt beim
    Einpassen zu einem Strich zusammenschrumpft.
    """
    if text_width(text, font_size) <= max_breite:
        return [text]
    zeilen: list[str] = []
    aktuell = ""
    for wort in text.split(" "):
        kandidat = f"{aktuell} {wort}".strip()
        if aktuell and text_width(kandidat, font_size) > max_breite:
            zeilen.append(aktuell)
            aktuell = wort
        else:
            aktuell = kandidat
    if aktuell:
        zeilen.append(aktuell)
    return zeilen


def measure(node: Node) -> tuple[float, float]:
    """Kastengröße aus der Beschriftung schätzen."""
    zeilen = node.lines
    breite = max((text_width(zeile) for zeile in zeilen), default=0.0) + 2 * NODE_PAD_X
    hoehe = len(zeilen) * LINE_HEIGHT + 2 * NODE_PAD_Y
    return max(breite, NODE_MIN_WIDTH), max(hoehe, 34.0)


# --- Layout: Schichten -------------------------------------------------------


def find_back_edges(ids: list[str], edges: list[Edge]) -> set[int]:
    """Indizes der Kanten, die einen Kreis schließen (iterative Tiefensuche).

    Iterativ statt rekursiv, damit auch ein Log mit sehr vielen Aktivitäten nicht
    an der Rekursionsgrenze scheitert.
    """
    nachfolger: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for index, kante in enumerate(edges):
        if not kante.is_self_loop:
            nachfolger[kante.source].append((kante.target, index))

    farbe: dict[str, int] = dict.fromkeys(ids, 0)  # 0 unbesucht, 1 auf Stapel, 2 fertig
    zurueck: set[int] = set()

    for start in ids:
        if farbe.get(start, 0) != 0:
            continue
        farbe[start] = 1
        stapel = [(start, iter(nachfolger[start]))]
        while stapel:
            knoten, nachbarn = stapel[-1]
            naechster = next(nachbarn, None)
            if naechster is None:
                farbe[knoten] = 2
                stapel.pop()
                continue
            ziel, index = naechster
            if farbe.get(ziel, 0) == 1:
                zurueck.add(index)
            elif farbe.get(ziel, 0) == 0:
                farbe[ziel] = 1
                stapel.append((ziel, iter(nachfolger[ziel])))
    return zurueck


def assign_ranks(ids: list[str], edges: list[Edge], back: set[int]) -> dict[str, int]:
    """Rang über den längsten Weg — nur über Vorwärtskanten, also kreisfrei."""
    rang = dict.fromkeys(ids, 0)
    vorwaerts = [
        kante
        for index, kante in enumerate(edges)
        if index not in back and not kante.is_self_loop
    ]
    for _durchlauf in range(len(ids) + 1):
        geaendert = False
        for kante in vorwaerts:
            neu = rang.get(kante.source, 0) + 1
            if neu > rang.get(kante.target, 0):
                rang[kante.target] = neu
                geaendert = True
        if not geaendert:
            break
    return rang


def order_within_ranks(
    ids: list[str], edges: list[Edge], rang: dict[str, int], durchlaeufe: int = 4
) -> dict[str, int]:
    """Reihenfolge je Rang über das Baryzentrum der Nachbarn glätten."""
    nach_rang: dict[int, list[str]] = defaultdict(list)
    for knoten_id in ids:
        nach_rang[rang[knoten_id]].append(knoten_id)

    nachbarn_links: dict[str, list[str]] = defaultdict(list)
    nachbarn_rechts: dict[str, list[str]] = defaultdict(list)
    for kante in edges:
        if kante.is_self_loop:
            continue
        nachbarn_links[kante.target].append(kante.source)
        nachbarn_rechts[kante.source].append(kante.target)

    position = {
        knoten_id: index
        for reihe in nach_rang.values()
        for index, knoten_id in enumerate(reihe)
    }

    for durchlauf in range(durchlaeufe):
        abwaerts = durchlauf % 2 == 0
        for rang_nummer in sorted(nach_rang, reverse=not abwaerts):
            reihe = nach_rang[rang_nummer]
            nachbarn = nachbarn_links if abwaerts else nachbarn_rechts

            def schluessel(knoten_id: str) -> tuple[float, str]:
                bezug = [
                    position[nachbar]
                    for nachbar in nachbarn[knoten_id]
                    if nachbar in position and rang.get(nachbar) != rang_nummer
                ]
                if not bezug:
                    return (float(position[knoten_id]), knoten_id)
                return (sum(bezug) / len(bezug), knoten_id)

            reihe.sort(key=schluessel)
            for index, knoten_id in enumerate(reihe):
                position[knoten_id] = index

    return position


SELF_LOOP_HEADROOM = 52.0


def layout_layered(nodes: list[Node], edges: list[Edge]) -> dict[str, Placed]:
    """Platziert Knoten in Spalten von links nach rechts."""
    ids = [node.node_id for node in nodes]
    mit_schleife = {kante.source for kante in edges if kante.is_self_loop}
    eingehend = dict.fromkeys(ids, 0)
    for kante in edges:
        if not kante.is_self_loop and kante.target in eingehend:
            eingehend[kante.target] += 1
    # Quellen zuerst durchsuchen: das ergibt die natürlichere Flussrichtung.
    suchreihenfolge = sorted(ids, key=lambda knoten_id: (eingehend[knoten_id], ids.index(knoten_id)))

    back = find_back_edges(suchreihenfolge, edges)
    rang = assign_ranks(ids, edges, back)
    position = order_within_ranks(ids, edges, rang)

    platziert = {
        node.node_id: Placed(node=node, rank=rang[node.node_id], order=position[node.node_id])
        for node in nodes
    }
    for eintrag in platziert.values():
        eintrag.width, eintrag.height = measure(eintrag.node)

    nach_rang: dict[int, list[Placed]] = defaultdict(list)
    for eintrag in platziert.values():
        nach_rang[eintrag.rank].append(eintrag)
    for reihe in nach_rang.values():
        reihe.sort(key=lambda eintrag: eintrag.order)

    # Ein Knoten mit Selbstschleife braucht Platz über sich: die Schleife wird
    # als Bogen oberhalb des Kastens gezeichnet und liefe sonst mitten durch den
    # Knoten, der zufällig darüber steht.
    kopfraum = {
        knoten_id: (SELF_LOOP_HEADROOM if knoten_id in mit_schleife else 0.0)
        for knoten_id in ids
    }

    x = 0.0
    for rang_nummer in sorted(nach_rang):
        reihe = nach_rang[rang_nummer]
        spaltenbreite = max(eintrag.width for eintrag in reihe)
        gesamthoehe = (
            sum(e.height + kopfraum[e.node.node_id] for e in reihe)
            + ROW_GAP * (len(reihe) - 1)
        )
        y = -gesamthoehe / 2
        for eintrag in reihe:
            y += kopfraum[eintrag.node.node_id]
            eintrag.x = x + (spaltenbreite - eintrag.width) / 2
            eintrag.y = y
            y += eintrag.height + ROW_GAP
        x += spaltenbreite + RANK_GAP

    return platziert


# --- Zeichnen: Grundbausteine ------------------------------------------------


def escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


@dataclass
class Canvas:
    """Sammelt SVG-Elemente und merkt sich die belegte Fläche."""

    teile: list[str] = field(default_factory=list)
    min_x: float = 0.0
    min_y: float = 0.0
    max_x: float = 0.0
    max_y: float = 0.0
    _leer: bool = True

    def erfasse(self, x: float, y: float) -> None:
        if self._leer:
            self.min_x = self.max_x = x
            self.min_y = self.max_y = y
            self._leer = False
            return
        self.min_x = min(self.min_x, x)
        self.max_x = max(self.max_x, x)
        self.min_y = min(self.min_y, y)
        self.max_y = max(self.max_y, y)

    def rechteck(self, x, y, breite, hoehe, fill, stroke, penwidth=1.0, radius=NODE_RADIUS):
        self.teile.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{breite:.1f}" height="{hoehe:.1f}" '
            f'rx="{radius:.1f}" ry="{radius:.1f}" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{penwidth:.2f}"/>'
        )
        self.erfasse(x, y)
        self.erfasse(x + breite, y + hoehe)

    def text(self, x, y, inhalt, size=FONT_SIZE, fill="#263238", anchor="middle", weight="normal"):
        self.teile.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size:.1f}" '
            f'fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{escape(inhalt)}</text>'
        )
        # Die belegte Fläche hängt vom Anker ab: linksbündiger Text wächst nach
        # rechts, nicht nach beiden Seiten. Ohne diese Unterscheidung wird die
        # Zeichenfläche um die halbe Textbreite zu groß und der Inhalt verrutscht.
        breite = text_width(inhalt, size)
        if anchor == "start":
            links, rechts = x, x + breite
        elif anchor == "end":
            links, rechts = x - breite, x
        else:
            links, rechts = x - breite / 2, x + breite / 2
        self.erfasse(links, y - size)
        self.erfasse(rechts, y + size * 0.4)

    def pfad(self, d: str, stroke: str, penwidth: float) -> None:
        self.teile.append(
            f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{penwidth:.2f}" '
            f'stroke-linecap="round"/>'
        )

    def polygon(self, punkte: list[tuple[float, float]], fill: str) -> None:
        text = " ".join(f"{x:.1f},{y:.1f}" for x, y in punkte)
        self.teile.append(f'<polygon points="{text}" fill="{fill}"/>')
        for x, y in punkte:
            self.erfasse(x, y)


def _bezier_punkt(p0, p1, p2, p3, t=0.5) -> tuple[float, float]:
    eins = 1 - t
    x = eins**3 * p0[0] + 3 * eins**2 * t * p1[0] + 3 * eins * t**2 * p2[0] + t**3 * p3[0]
    y = eins**3 * p0[1] + 3 * eins**2 * t * p1[1] + 3 * eins * t**2 * p2[1] + t**3 * p3[1]
    return x, y


def _pfeilspitze(canvas: Canvas, spitze, richtung, farbe: str) -> None:
    laenge = (richtung[0] ** 2 + richtung[1] ** 2) ** 0.5 or 1.0
    ex, ey = richtung[0] / laenge, richtung[1] / laenge
    basis = (spitze[0] - ex * ARROW_LENGTH, spitze[1] - ey * ARROW_LENGTH)
    quer = (-ey * ARROW_WIDTH / 2, ex * ARROW_WIDTH / 2)
    canvas.polygon(
        [
            spitze,
            (basis[0] + quer[0], basis[1] + quer[1]),
            (basis[0] - quer[0], basis[1] - quer[1]),
        ],
        farbe,
    )


def _kantenbeschriftung(canvas: Canvas, x: float, y: float, text: str, farbe: str) -> None:
    if not text:
        return
    breite = text_width(text, EDGE_FONT_SIZE) + 8
    hoehe = EDGE_FONT_SIZE + 6
    canvas.teile.append(
        f'<rect x="{x - breite / 2:.1f}" y="{y - hoehe / 2:.1f}" width="{breite:.1f}" '
        f'height="{hoehe:.1f}" rx="3" ry="3" fill="#ffffff" fill-opacity="0.88" '
        f'stroke="none"/>'
    )
    canvas.erfasse(x - breite / 2, y - hoehe / 2)
    canvas.erfasse(x + breite / 2, y + hoehe / 2)
    canvas.text(x, y + EDGE_FONT_SIZE * 0.35, text, size=EDGE_FONT_SIZE, fill=farbe)


def _zeichne_knoten(canvas: Canvas, eintrag: Placed) -> None:
    node = eintrag.node
    if node.shape == "plaintext":
        y = eintrag.top + NODE_PAD_Y + FONT_SIZE
        for zeile in node.lines:
            canvas.text(eintrag.left, y, zeile, fill=node.font_color, anchor="start")
            y += LINE_HEIGHT
        return

    if node.peripheries > 1:
        canvas.rechteck(
            eintrag.left - 3.5,
            eintrag.top - 3.5,
            eintrag.width + 7,
            eintrag.height + 7,
            "none",
            node.border,
            node.penwidth,
            NODE_RADIUS + 3,
        )
    canvas.rechteck(
        eintrag.left,
        eintrag.top,
        eintrag.width,
        eintrag.height,
        node.fill,
        node.border,
        max(node.penwidth, 1.2),
    )
    zeilen = node.lines
    start_y = eintrag.cy - (len(zeilen) - 1) * LINE_HEIGHT / 2 + FONT_SIZE * 0.35
    for index, zeile in enumerate(zeilen):
        canvas.text(eintrag.cx, start_y + index * LINE_HEIGHT, zeile, fill=node.font_color)


def _zeichne_kante(
    canvas: Canvas, kante: Edge, von: Placed, nach: Placed
) -> tuple[float, float, str, str] | None:
    """Zeichnet Linie und Pfeilspitze; gibt die Position der Beschriftung zurück.

    Die Beschriftung selbst wird bewusst nicht hier gezeichnet, sondern zuletzt
    über allem — sonst verschwindet sie unter einem Knotenkasten, und im Bild
    fehlt scheinbar eine Angabe.
    """
    if kante.is_self_loop:
        links = (von.cx - 14, von.top)
        rechts = (von.cx + 14, von.top)
        hoch = von.top - 42
        d = (
            f"M {links[0]:.1f} {links[1]:.1f} "
            f"C {links[0] - 20:.1f} {hoch:.1f} {rechts[0] + 20:.1f} {hoch:.1f} "
            f"{rechts[0]:.1f} {rechts[1]:.1f}"
        )
        canvas.pfad(d, kante.color, kante.penwidth)
        canvas.erfasse(von.cx, hoch - 6)
        _pfeilspitze(canvas, rechts, (0, 1), kante.color)
        return (von.cx, hoch + 4, kante.label, kante.color)

    if nach.left > von.right:  # Vorwärtskante
        start = (von.right, von.cy)
        ende = (nach.left, nach.cy)
        versatz = max(28.0, (ende[0] - start[0]) / 2)
        p1 = (start[0] + versatz, start[1])
        p2 = (ende[0] - versatz, ende[1])
        richtung = (ende[0] - p2[0], ende[1] - p2[1])
    else:  # Rückwärts- oder Flachkante: unten herum führen
        start = (von.cx, von.bottom)
        ende = (nach.cx, nach.bottom)
        tiefe = max(von.bottom, nach.bottom) + 52
        p1 = (start[0], tiefe)
        p2 = (ende[0], tiefe)
        richtung = (ende[0] - p2[0], ende[1] - p2[1])
        canvas.erfasse(min(start[0], ende[0]), tiefe + 6)
        canvas.erfasse(max(start[0], ende[0]), tiefe + 6)

    d = (
        f"M {start[0]:.1f} {start[1]:.1f} C {p1[0]:.1f} {p1[1]:.1f} "
        f"{p2[0]:.1f} {p2[1]:.1f} {ende[0]:.1f} {ende[1]:.1f}"
    )
    canvas.pfad(d, kante.color, kante.penwidth)
    _pfeilspitze(canvas, ende, richtung, kante.color)

    mitte = _bezier_punkt(start, p1, p2, ende)
    return (mitte[0], mitte[1], kante.label, kante.color)


# --- Zusammensetzen ----------------------------------------------------------


def _zeichne_titel(canvas: Canvas, graph: Graph, x: float, y: float) -> float:
    for index, zeile in enumerate(graph.title_lines):
        groesse = TITLE_FONT_SIZE if index == 0 else SUBTITLE_FONT_SIZE
        gewicht = "bold" if index == 0 else "normal"
        farbe = "#1a237e" if index == 0 else "#455a64"
        canvas.text(x, y, zeile, size=groesse, fill=farbe, anchor="start", weight=gewicht)
        y += groesse + 7
    return y


def _zeichne_legende(canvas: Canvas, legend: Legend, x: float, y: float) -> None:
    if not legend.entries:
        return
    zeilen: list[tuple[str | None, str]] = []
    for eintrag in legend.entries:
        for zeile in eintrag.text.split("\n"):
            if zeile.strip():
                zeilen.append((eintrag.color, zeile))

    breite = max(text_width(zeile, CAPTION_FONT_SIZE) for _farbe, zeile in zeilen) + 60
    hoehe = len(zeilen) * (LINE_HEIGHT + 1) + 34
    canvas.rechteck(x, y, breite, hoehe, "#fafafa", "#cfd8dc", 1.0, 6)
    canvas.text(
        x + 14, y + 20, legend.title, size=CAPTION_FONT_SIZE + 1,
        fill="#37474f", anchor="start", weight="bold",
    )
    zeilen_y = y + 20 + LINE_HEIGHT + 4
    for farbe, zeile in zeilen:
        if farbe:
            canvas.teile.append(
                f'<rect x="{x + 14:.1f}" y="{zeilen_y - 8:.1f}" width="22" height="9" '
                f'rx="2" ry="2" fill="{farbe}"/>'
            )
        canvas.text(
            x + 44, zeilen_y, zeile, size=CAPTION_FONT_SIZE,
            fill="#37474f" if farbe else "#546e7a", anchor="start",
        )
        zeilen_y += LINE_HEIGHT + 1


def _render_layered(graph: Graph) -> Canvas:
    canvas = Canvas()
    platziert = layout_layered(graph.nodes, graph.edges)

    # Reihenfolge: Linien, dann Knoten (die Kästen verdecken die Linienenden),
    # dann die Beschriftungen ganz oben, damit keine verdeckt wird.
    beschriftungen: list[tuple[float, float, str, str]] = []
    for kante in graph.edges:
        von, nach = platziert.get(kante.source), platziert.get(kante.target)
        if von is None or nach is None:
            continue
        eintrag = _zeichne_kante(canvas, kante, von, nach)
        if eintrag is not None:
            beschriftungen.append(eintrag)
    for eintrag in platziert.values():
        _zeichne_knoten(canvas, eintrag)
    for x, y, text, farbe in beschriftungen:
        _kantenbeschriftung(canvas, x, y, text, farbe)
    return canvas


def _render_clusters(graph: Graph) -> Canvas:
    canvas = Canvas()
    x = 0.0
    for cluster in graph.clusters:
        platziert: dict[str, Placed] = {}
        y = 0.0
        for node in cluster.nodes:
            eintrag = Placed(node=node)
            eintrag.width, eintrag.height = measure(node)
            eintrag.x, eintrag.y = x + CLUSTER_PAD, y + CLUSTER_PAD
            platziert[node.node_id] = eintrag
            y += eintrag.height + ROW_GAP

        if platziert:
            inhalt_breite = max(e.width for e in platziert.values())
            inhalt_hoehe = max(e.bottom for e in platziert.values()) - CLUSTER_PAD
        else:
            inhalt_breite, inhalt_hoehe = NODE_MIN_WIDTH, 20.0

        for eintrag in platziert.values():  # innerhalb des Clusters zentrieren
            eintrag.x = x + CLUSTER_PAD + (inhalt_breite - eintrag.width) / 2

        rahmen_breite = inhalt_breite + 2 * CLUSTER_PAD
        # Umbruch an der Spaltenbreite: so kann keine Beschriftung die Spalte
        # aufblähen, egal wie lang sie ist.
        umbruch_breite = max(rahmen_breite, MAX_CAPTION_WIDTH)
        beschriftung = [
            teil
            for zeile in cluster.caption_lines
            for teil in umbrechen(zeile, umbruch_breite)
        ]
        rahmen_hoehe = inhalt_hoehe + CLUSTER_PAD
        canvas.rechteck(
            x, 0.0, rahmen_breite, rahmen_hoehe, "#ffffff", cluster.color, cluster.penwidth, 9
        )

        for kante in cluster.edges:
            von, nach = platziert.get(kante.source), platziert.get(kante.target)
            if von is None or nach is None:
                continue
            start = (von.cx, von.bottom)
            ende = (nach.cx, nach.top)
            canvas.pfad(
                f"M {start[0]:.1f} {start[1]:.1f} L {ende[0]:.1f} {ende[1]:.1f}",
                kante.color,
                kante.penwidth,
            )
            _pfeilspitze(canvas, ende, (0, 1), kante.color)
        for eintrag in platziert.values():
            _zeichne_knoten(canvas, eintrag)

        text_y = rahmen_hoehe + LINE_HEIGHT + 2
        for index, zeile in enumerate(beschriftung):
            canvas.text(
                x + 2,
                text_y,
                zeile,
                size=CAPTION_FONT_SIZE,
                fill="#1b5e20" if index == 0 and cluster.penwidth > 1 else "#37474f",
                anchor="start",
                weight="bold" if index == 0 else "normal",
            )
            text_y += LINE_HEIGHT

        breiteste_zeile = max(
            (text_width(zeile, CAPTION_FONT_SIZE) for zeile in beschriftung), default=0.0
        )
        x += max(rahmen_breite, breiteste_zeile) + CLUSTER_GAP

    return canvas


def to_svg(graph: Graph) -> str:
    """Erzeugt ein vollständiges, eigenständiges SVG-Dokument."""
    inhalt = _render_clusters(graph) if graph.clusters else _render_layered(graph)

    kopf = Canvas()
    titel_hoehe = _zeichne_titel(kopf, graph, 0.0, TITLE_FONT_SIZE) if graph.title_lines else 0.0

    verschiebung_x = MARGIN - inhalt.min_x
    verschiebung_y = MARGIN + titel_hoehe - inhalt.min_y
    inhalt_breite = inhalt.max_x - inhalt.min_x
    inhalt_hoehe = inhalt.max_y - inhalt.min_y

    legende = Canvas()
    if graph.legend is not None and graph.legend.entries:
        _zeichne_legende(legende, graph.legend, MARGIN, MARGIN + titel_hoehe + inhalt_hoehe + 26)

    breite = max(inhalt_breite + 2 * MARGIN, legende.max_x + MARGIN, 360.0)
    hoehe = max(
        MARGIN + titel_hoehe + inhalt_hoehe + MARGIN,
        legende.max_y + MARGIN if legende.teile else 0.0,
    )

    teile = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{breite:.0f}" height="{hoehe:.0f}" '
        f'viewBox="0 0 {breite:.0f} {hoehe:.0f}">',
        f'<rect width="{breite:.0f}" height="{hoehe:.0f}" fill="#ffffff"/>',
        f'<g transform="translate({MARGIN:.1f}, {MARGIN:.1f})">',
        *kopf.teile,
        "</g>",
        f'<g transform="translate({verschiebung_x:.1f}, {verschiebung_y:.1f})">',
        *inhalt.teile,
        "</g>",
        *legende.teile,
        "</svg>",
    ]
    return "\n".join(teile) + "\n"
