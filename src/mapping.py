"""Spalten-Mapping: von den Spaltennamen einer fremden Datei auf unser Datenmodell.

Phase 1 setzte die Spaltennamen ``case_id``, ``activity``, ``timestamp`` voraus.
Echte Exporte heißen anders — ``Case ID``, ``concept:name``, ``Vorgangsnummer``.
Dieses Modul übersetzt zwischen beidem, ohne dass der Rest des Tools davon weiß:
``ingest.py`` liest weiterhin drei Rollen, nur die Quellspalten sind konfigurierbar.

Reihenfolge der Auflösung (die erste Quelle gewinnt):

1. explizites Mapping (``--map activity="concept:name"``)
2. Preset (``--mapping-preset xes``)
3. automatische Erkennung über bekannte Alias-Namen
4. die Standardnamen ``case_id`` / ``activity`` / ``timestamp``

Erkannt wird nie stillschweigend: das verwendete Mapping steht im Report.
"""

from __future__ import annotations

from dataclasses import dataclass

ROLES: tuple[str, ...] = ("case_id", "activity", "timestamp")

# Kandidaten für die automatische Erkennung, normalisiert (klein, ohne Leer- und
# Sonderzeichen). Bewusst knapp und überschneidungsfrei gehalten: ein Alias, der
# auf zwei Rollen passen könnte (z. B. das nackte "vorgang"), richtet mehr Schaden
# an als er nützt. Bei Mehrdeutigkeit wird abgebrochen statt geraten.
COLUMN_ALIASES: dict[str, frozenset[str]] = {
    "case_id": frozenset(
        {
            "case_id",
            "caseid",
            "case",
            "case:concept:name",
            "fall",
            "fall_id",
            "fallnummer",
            "fall_nr",
            "vorgangsnummer",
            "auftragsnummer",
            "prozessinstanz",
            "trace",
            "trace_id",
        }
    ),
    "activity": frozenset(
        {
            "activity",
            "activity_name",
            "concept:name",
            "aktivitaet",
            "aktivität",
            "aktivitaetsname",
            "schritt",
            "taetigkeit",
            "tätigkeit",
            "ereignis",
            "event_name",
            "eventname",
            "task",
        }
    ),
    "timestamp": frozenset(
        {
            "timestamp",
            "time:timestamp",
            "zeit",
            "zeitstempel",
            "zeitpunkt",
            "datum",
            "datum_uhrzeit",
            "datetime",
            "date_time",
            "complete_timestamp",
            "end_timestamp",
        }
    ),
}


class MappingError(Exception):
    """Das Mapping ließ sich nicht auflösen — mit Hinweis, was zu tun ist."""


@dataclass(frozen=True)
class ColumnMapping:
    """Welche Quellspalte welche Rolle im Datenmodell übernimmt."""

    case_id: str = "case_id"
    activity: str = "activity"
    timestamp: str = "timestamp"

    @property
    def source_columns(self) -> tuple[str, str, str]:
        return (self.case_id, self.activity, self.timestamp)

    def as_dict(self) -> dict[str, str]:
        return {"case_id": self.case_id, "activity": self.activity, "timestamp": self.timestamp}

    @property
    def is_identity(self) -> bool:
        """True, wenn die Quellspalten schon so heißen wie die Rollen."""
        return self.as_dict() == {rolle: rolle for rolle in ROLES}

    def describe(self) -> str:
        return ", ".join(f"{rolle} <- {spalte!r}" for rolle, spalte in self.as_dict().items())

    @classmethod
    def from_dict(cls, werte: dict[str, str]) -> "ColumnMapping":
        unbekannt = sorted(set(werte) - set(ROLES))
        if unbekannt:
            raise MappingError(
                f"Unbekannte Rolle(n) im Mapping: {', '.join(unbekannt)}. "
                f"Erlaubt sind: {', '.join(ROLES)}"
            )
        leer = sorted(rolle for rolle, spalte in werte.items() if not str(spalte).strip())
        if leer:
            raise MappingError(f"Leere Quellspalte für Rolle(n): {', '.join(leer)}")
        basis = cls().as_dict()
        basis.update({rolle: str(spalte).strip() for rolle, spalte in werte.items()})
        return cls(**basis)

    @classmethod
    def preset(cls, name: str) -> "ColumnMapping":
        try:
            return PRESETS[name]
        except KeyError:
            raise MappingError(
                f"Unbekanntes Preset {name!r}. Verfügbar: {', '.join(sorted(PRESETS))}"
            ) from None


PRESETS: dict[str, ColumnMapping] = {
    # Standard: die Spalten heißen bereits wie die Rollen (Phase-1-Verhalten).
    "default": ColumnMapping(),
    # XES-Standardfelder, wie sie CSV-Exporte aus pm4py/ProM tragen.
    "xes": ColumnMapping(
        case_id="case:concept:name",
        activity="concept:name",
        timestamp="time:timestamp",
    ),
}


def normalize_column(name: str) -> str:
    """Vergleichsform eines Spaltennamens: klein, ohne Rand-/Sonderzeichen."""
    text = (name or "").strip().casefold()
    for zeichen in (" ", "-", ".", "/"):
        text = text.replace(zeichen, "_")
    while "__" in text:
        text = text.replace("__", "_")
    return text.strip("_")


def parse_map_arguments(eintraege: list[str]) -> dict[str, str]:
    """Wandelt CLI-Angaben der Form ``rolle=Spaltenname`` in ein Dict."""
    werte: dict[str, str] = {}
    for eintrag in eintraege:
        if "=" not in eintrag:
            raise MappingError(
                f"Mapping {eintrag!r} nicht verstanden — erwartet wird rolle=Spaltenname, "
                f'z. B. --map activity="concept:name"'
            )
        rolle, _, spalte = eintrag.partition("=")
        werte[rolle.strip()] = spalte
    return werte


def detect_mapping(header: list[str]) -> tuple[ColumnMapping, list[str]]:
    """Erkennt das Mapping anhand bekannter Alias-Namen.

    Gibt das Mapping und eine Liste von Klartext-Notizen zurück (welche Spalte
    wofür erkannt wurde). Bei Mehrdeutigkeit wird abgebrochen — zwei plausible
    Kandidaten für dieselbe Rolle sind kein Fall für eine Vermutung.
    """
    normalisiert = {spalte: normalize_column(spalte) for spalte in header}
    gefunden: dict[str, str] = {}
    notizen: list[str] = []

    for rolle in ROLES:
        exakt = [spalte for spalte, norm in normalisiert.items() if norm == normalize_column(rolle)]
        kandidaten = exakt or [
            spalte
            for spalte, norm in normalisiert.items()
            if norm in {normalize_column(alias) for alias in COLUMN_ALIASES[rolle]}
        ]
        if not kandidaten:
            raise MappingError(
                f"Keine Spalte für die Rolle {rolle!r} gefunden. "
                f"Vorhandene Spalten: {', '.join(header)}. "
                f'Bitte explizit angeben, z. B. --map {rolle}="Spaltenname"'
            )
        if len(kandidaten) > 1:
            raise MappingError(
                f"Mehrdeutig: für die Rolle {rolle!r} passen mehrere Spalten "
                f"({', '.join(sorted(kandidaten))}). "
                f'Bitte explizit angeben, z. B. --map {rolle}="{sorted(kandidaten)[0]}"'
            )
        gefunden[rolle] = kandidaten[0]
        if kandidaten[0] != rolle:
            notizen.append(f"{rolle} <- {kandidaten[0]!r} (automatisch erkannt)")

    return ColumnMapping(**gefunden), notizen


def resolve_mapping(
    header: list[str],
    explizit: ColumnMapping | None = None,
    auto: bool = True,
) -> tuple[ColumnMapping, list[str]]:
    """Bestimmt das zu verwendende Mapping und begründet die Wahl."""
    if explizit is not None:
        return explizit, [f"Mapping explizit vorgegeben: {explizit.describe()}"]

    standard = ColumnMapping()
    if all(spalte in header for spalte in standard.source_columns):
        return standard, []

    if not auto:
        raise MappingError(
            f"Die Standardspalten {', '.join(standard.source_columns)} fehlen und die "
            f"automatische Erkennung ist abgeschaltet. Vorhandene Spalten: "
            f"{', '.join(header)}"
        )

    return detect_mapping(header)
