"""Tests für die Variantenerkennung in discovery.py.

Sollwerte aus tests/testdaten_README.md.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.discovery import (
    DfgCompletenessError,
    Variant,
    VariantAnalysis,
    build_variants,
    verify_variants,
)
from src.ingest import Event

HAPPY_PATH = ("Antrag eingegangen", "Pruefung", "Genehmigung")


def test_acht_varianten(ingest):
    analyse = build_variants(ingest.cases)
    assert analyse.variant_count == 8
    assert analyse.case_count == 14


def test_happy_path_ist_die_haeufigste_folge(ingest):
    analyse = build_variants(ingest.cases)
    happy = analyse.happy_path
    assert happy.sequence == HAPPY_PATH
    assert happy.count == 5
    assert happy.cases == ("C3", "C6", "C7", "C10", "C11")
    assert analyse.share(happy) == pytest.approx(5 / 14)


def test_happy_path_ist_hier_eindeutig(ingest):
    analyse = build_variants(ingest.cases)
    assert not analyse.happy_path_is_tied


def test_alle_varianten_mit_haeufigkeit(ingest):
    analyse = build_variants(ingest.cases)
    gefunden = {variante.sequence: variante.count for variante in analyse.variants}
    assert gefunden == {
        HAPPY_PATH: 5,
        ("Antrag eingegangen", "Genehmigung"): 2,
        ("Antrag eingegangen", "Pruefung", "Nachfrage", "Pruefung", "Genehmigung"): 2,
        ("Antrag eingegangen",): 1,
        ("Antrag eingegangen", "Pruefung", "Genehmigung", "Auszahlung"): 1,
        ("Antrag eingegangen", "Pruefung", "Pruefung", "Genehmigung"): 1,
        ("Antrag eingegangen", "pruefung", "Genehmigung"): 1,
        ("Pruefung", "Genehmigung"): 1,
    }


def test_sortierung_absteigend_dann_alphabetisch(ingest):
    analyse = build_variants(ingest.cases)
    anzahlen = [variante.count for variante in analyse.variants]
    assert anzahlen == sorted(anzahlen, reverse=True)
    # Rang 2 und 3 haben beide 2 Fälle -> alphabetisch nach der Folge
    assert analyse.variants[1].sequence < analyse.variants[2].sequence


def test_abdeckung_der_top_varianten(ingest):
    analyse = build_variants(ingest.cases)
    assert analyse.coverage(1) == pytest.approx(5 / 14)
    assert analyse.coverage(3) == pytest.approx(9 / 14)
    assert analyse.coverage(8) == pytest.approx(1.0)


def test_gross_kleinschreibung_erzeugt_eigene_variante(ingest):
    """C12 nutzt 'pruefung' — das ist für den Algorithmus ein anderer Schritt (V07)."""
    analyse = build_variants(ingest.cases)
    variante = next(v for v in analyse.variants if v.cases == ("C12",))
    assert variante.sequence == ("Antrag eingegangen", "pruefung", "Genehmigung")


def test_duplikat_erzeugt_eigene_variante(ingest_mit_duplikaten):
    analyse = build_variants(ingest_mit_duplikaten.cases)
    assert analyse.variant_count == 9
    assert analyse.happy_path.count == 4  # C3 wandert in eine eigene Variante
    assert any(
        v.sequence == ("Antrag eingegangen", "Pruefung", "Genehmigung", "Genehmigung")
        for v in analyse.variants
    )


# --- Selbsttest --------------------------------------------------------------


def test_selbsttest_besteht(ingest):
    analyse = build_variants(ingest.cases)
    verify_variants(analyse, ingest.cases)  # darf nicht werfen
    assert sum(v.count for v in analyse.variants) == ingest.case_count


def test_selbsttest_erkennt_verlorenen_fall(ingest):
    analyse = build_variants(ingest.cases)
    beschnitten = VariantAnalysis(variants=analyse.variants[1:], case_count=analyse.case_count)
    with pytest.raises(DfgCompletenessError, match="Differenz"):
        verify_variants(beschnitten, ingest.cases)


def test_selbsttest_erkennt_doppelt_einsortierten_fall():
    """Die Summe stimmt (2 = 2 Cases), aber X ist doppelt und Y fehlt.

    Genau dafür reicht die Abzählung allein nicht — es braucht die zweite Prüfung
    auf Eindeutigkeit der Zuordnung.
    """
    cases = {
        "X": [_event("X", "A", 0), _event("X", "B", 1)],
        "Y": [_event("Y", "A", 0), _event("Y", "B", 1)],
    }
    doppelt = VariantAnalysis(
        variants=(
            Variant(sequence=("A", "B"), cases=("X",)),
            Variant(sequence=("A",), cases=("X",)),
        ),
        case_count=2,
    )
    with pytest.raises(DfgCompletenessError, match="mehreren"):
        verify_variants(doppelt, cases)


# --- Randfälle ---------------------------------------------------------------


def test_leeres_log():
    analyse = build_variants({})
    assert analyse.variant_count == 0
    assert analyse.happy_path is None
    assert analyse.coverage(3) == 0.0
    verify_variants(analyse, {})


def test_gleichstand_wird_gemeldet():
    """Zwei gleich häufige Varianten -> 'die häufigste' ist keine Aussage mehr."""
    cases = {
        "A1": [_event("A1", "X", 0), _event("A1", "Y", 1)],
        "A2": [_event("A2", "X", 0), _event("A2", "Y", 1)],
        "B1": [_event("B1", "X", 0), _event("B1", "Z", 1)],
        "B2": [_event("B2", "X", 0), _event("B2", "Z", 1)],
    }
    analyse = build_variants(cases)
    assert analyse.happy_path_is_tied
    assert analyse.happy_path.sequence == ("X", "Y")  # deterministisch, alphabetisch


def test_variant_as_text():
    variante = Variant(sequence=("A", "B"), cases=("X",))
    assert variante.as_text() == "A → B"
    assert variante.length == 2
    assert Variant(sequence=(), cases=("X",)).as_text() == "(leer)"


def _event(case_id: str, activity: str, stunde: int) -> Event:
    return Event(
        case_id=case_id,
        activity=activity,
        timestamp=datetime(2024, 1, 1) + timedelta(hours=stunde),
        line_no=stunde + 2,
    )
