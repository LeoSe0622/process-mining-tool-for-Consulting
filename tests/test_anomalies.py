"""Tests für anomalies.py — Rework, Wartezeit-Ausreißer, seltene Pfade.

Sollwerte aus tests/testdaten_README.md. Die Perzentil-Schwellen sind dort von
Hand nachgerechnet; hier stehen dieselben Zahlen als Zusicherung.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from src.anomalies import (
    all_outliers,
    collapse_repeats,
    edge_case_coverage,
    find_rare_paths,
    find_rework,
    find_waiting_time_outliers,
    rework_in_case,
    waiting_times,
)
from src.ingest import Event
from src.metrics import percentile


# --------------------------------------------------------------------------
# Rework
# --------------------------------------------------------------------------


def test_rework_nur_pruefung_in_c2_und_c9(ingest):
    befunde = find_rework(ingest.cases)
    assert len(befunde) == 1
    befund = befunde[0]
    assert befund.activity == "Pruefung"
    assert befund.cases == ("C2", "C9")
    assert befund.case_count == 2
    assert befund.repetitions == 2


def test_direkte_wiederholung_ist_kein_rework(ingest):
    """C8 hat Pruefung → Pruefung direkt hintereinander — das ist keine Schleife."""
    assert rework_in_case(ingest.cases["C8"]) == {}
    betroffene = {case for befund in find_rework(ingest.cases) for case in befund.cases}
    assert "C8" not in betroffene


def test_rework_erkennt_den_ruecksprung_in_c2(ingest):
    assert rework_in_case(ingest.cases["C2"]) == {"Pruefung": 1}


def test_duplikat_erzeugt_kein_rework(ingest_mit_duplikaten):
    """Genehmigung → Genehmigung in C3 steht direkt hintereinander."""
    assert rework_in_case(ingest_mit_duplikaten.cases["C3"]) == {}
    assert find_rework(ingest_mit_duplikaten.cases) == find_rework(
        {cid: ev for cid, ev in ingest_mit_duplikaten.cases.items()}
    )


@pytest.mark.parametrize(
    "folge, erwartet",
    [
        (["A", "B", "C"], ["A", "B", "C"]),
        (["A", "A", "B"], ["A", "B"]),
        (["A", "A", "A"], ["A"]),
        (["A", "B", "A"], ["A", "B", "A"]),
        ([], []),
    ],
)
def test_collapse_repeats(folge, erwartet):
    assert collapse_repeats(folge) == erwartet


@pytest.mark.parametrize(
    "folge, erwartet",
    [
        (["A", "B", "A"], {"A": 1}),
        (["A", "B", "A", "B", "A"], {"A": 2, "B": 1}),
        (["A", "A", "B"], {}),
        (["A", "A", "B", "A"], {"A": 1}),  # Direktwiederholung zählt einmal
        (["A", "B", "C"], {}),
    ],
)
def test_rework_in_case_generisch(folge, erwartet):
    events = [_event("X", name, stunde) for stunde, name in enumerate(folge)]
    assert rework_in_case(events) == erwartet


def test_rework_sortierung_nach_betroffenen_faellen():
    cases = {
        "1": [_event("1", n, i) for i, n in enumerate(["A", "B", "A"])],
        "2": [_event("2", n, i) for i, n in enumerate(["A", "B", "A"])],
        "3": [_event("3", n, i) for i, n in enumerate(["C", "D", "C"])],
    }
    befunde = find_rework(cases)
    assert [b.activity for b in befunde] == ["A", "C"]
    assert befunde[0].case_count == 2


# --------------------------------------------------------------------------
# Wartezeit-Ausreißer
# --------------------------------------------------------------------------


def test_perzentil_rechnung_von_hand():
    """Beispiel aus testdaten_README.md, Kante Antrag eingegangen → Pruefung."""
    werte = [0, 3600, 7200, 9000, 10800, 14400, 16200, 24300, 604800]
    assert percentile(werte, 90) == pytest.approx(140400.0)
    assert percentile(werte, 50) == pytest.approx(10800.0)


def test_perzentil_rechnung_zweite_kante():
    werte = [64800, 72000, 82800, 82800, 82800, 90000, 90000, 95400, 154800, 244800]
    assert percentile(werte, 90) == pytest.approx(163800.0)
    assert percentile(werte, 50) == pytest.approx(86400.0)


@pytest.mark.parametrize(
    "werte, p, erwartet",
    [
        ([10], 90, 10.0),
        ([1, 2], 0, 1.0),
        ([1, 2], 100, 2.0),
        ([1, 2, 3, 4], 50, 2.5),
    ],
)
def test_perzentil_randfaelle(werte, p, erwartet):
    assert percentile(werte, p) == pytest.approx(erwartet)


def test_perzentil_ohne_werte():
    assert percentile([], 90) is None


def test_perzentil_ausserhalb_des_bereichs():
    with pytest.raises(ValueError):
        percentile([1, 2], 101)


def test_wartezeiten_je_kante(ingest):
    zeiten = waiting_times(ingest.cases)
    antrag_pruefung = sorted(
        b.seconds for b in zeiten[("Antrag eingegangen", "Pruefung")]
    )
    assert antrag_pruefung == [0, 3600, 7200, 9000, 10800, 14400, 16200, 24300, 604800]
    pruefung_genehmigung = sorted(
        b.seconds for b in zeiten[("Pruefung", "Genehmigung")]
    )
    assert pruefung_genehmigung == [
        64800, 72000, 82800, 82800, 82800, 90000, 90000, 95400, 154800, 244800
    ]


def test_genau_zwei_ausreisser(ingest):
    statistiken = find_waiting_time_outliers(ingest.cases)
    ausreisser = all_outliers(statistiken)
    assert len(ausreisser) == 2
    assert [(b.transition, b.case_id, b.seconds) for b in ausreisser] == [
        (("Antrag eingegangen", "Pruefung"), "C10", 604800.0),
        (("Pruefung", "Genehmigung"), "C9", 244800.0),
    ]


def test_ausreisser_nennen_die_zeilen(ingest):
    ausreisser = all_outliers(find_waiting_time_outliers(ingest.cases))
    c10 = next(b for b in ausreisser if b.case_id == "C10")
    assert (c10.from_line, c10.to_line) == (36, 37)


def test_schwellen_entsprechen_der_handrechnung(ingest):
    statistiken = {s.transition: s for s in find_waiting_time_outliers(ingest.cases)}
    assert statistiken[("Antrag eingegangen", "Pruefung")].threshold == pytest.approx(140400)
    assert statistiken[("Pruefung", "Genehmigung")].threshold == pytest.approx(163800)


def test_kanten_unter_der_mindestzahl_werden_nicht_bewertet(ingest):
    statistiken = {s.transition: s for s in find_waiting_time_outliers(ingest.cases)}
    selten = statistiken[("Genehmigung", "Auszahlung")]
    assert selten.observations == 1
    assert selten.evaluated is False
    assert selten.threshold is None
    assert selten.outliers == ()


def test_nur_zwei_kanten_werden_bewertet(ingest):
    bewertet = [s.transition for s in find_waiting_time_outliers(ingest.cases) if s.evaluated]
    assert sorted(bewertet) == [
        ("Antrag eingegangen", "Pruefung"),
        ("Pruefung", "Genehmigung"),
    ]


def test_mindestzahl_ist_einstellbar(ingest):
    """Mit min_observations=1 wird jede Kante bewertet — und liefert Tautologien."""
    statistiken = find_waiting_time_outliers(ingest.cases, min_observations=1)
    assert all(s.evaluated for s in statistiken)


def test_ausreisser_ist_echt_groesser_als_die_schwelle():
    """Ein Wert genau auf der Schwelle ist kein Ausreißer."""
    cases = {
        str(nummer): [_event(str(nummer), "A", 0), _event(str(nummer), "B", nummer)]
        for nummer in range(1, 11)
    }
    statistiken = find_waiting_time_outliers(cases, min_observations=5)
    stats = statistiken[0]
    assert all(b.seconds > stats.threshold for b in stats.outliers)


def test_perzentil_ist_einstellbar(ingest):
    streng = find_waiting_time_outliers(ingest.cases, p=50.0)
    assert len(all_outliers(streng)) > 2  # niedrigere Schwelle -> mehr Treffer


def test_leeres_log_hat_keine_wartezeiten():
    assert find_waiting_time_outliers({}) == []
    assert all_outliers([]) == []


# --------------------------------------------------------------------------
# Seltene Pfade
# --------------------------------------------------------------------------


def test_bei_ein_prozent_kein_befund(ingest):
    """14 Fälle: die seltenste Kante liegt bei 7,1 % — die 1-%-Schwelle greift nicht."""
    assert find_rare_paths(ingest.cases) == []


def test_bei_zehn_prozent_vier_kanten(ingest):
    pfade = find_rare_paths(ingest.cases, threshold=0.10)
    assert [pfad.transition for pfad in pfade] == [
        ("Antrag eingegangen", "pruefung"),
        ("Genehmigung", "Auszahlung"),
        ("Pruefung", "Pruefung"),
        ("pruefung", "Genehmigung"),
    ]
    assert all(pfad.case_count == 1 for pfad in pfade)
    assert all(pfad.share == pytest.approx(1 / 14) for pfad in pfade)


def test_abdeckung_zaehlt_faelle_nicht_haeufigkeiten(ingest):
    abdeckung = edge_case_coverage(ingest.cases)
    assert abdeckung[("Antrag eingegangen", "Pruefung")] == {
        "C1", "C2", "C3", "C6", "C7", "C8", "C9", "C10", "C11"
    }
    assert abdeckung[("Pruefung", "Pruefung")] == {"C8"}


def test_mehrfaches_vorkommen_in_einem_fall_bleibt_ein_fall():
    """Fünfmal dieselbe Kante in einem Fall ist ein Sonderweg, kein häufiger Pfad."""
    folge = ["A", "B", "A", "B", "A", "B"]
    cases = {"sonderfall": [_event("sonderfall", n, i) for i, n in enumerate(folge)]}
    cases.update(
        {
            f"normal{nummer}": [
                _event(f"normal{nummer}", "A", 0), _event(f"normal{nummer}", "C", 1)
            ]
            for nummer in range(9)
        }
    )
    pfade = {pfad.transition: pfad for pfad in find_rare_paths(cases, threshold=0.15)}
    ab = pfade[("A", "B")]
    assert ab.case_count == 1  # nur ein Fall...
    assert ab.occurrences == 3  # ...obwohl die Kante dreimal auftritt
    assert ab.share == pytest.approx(0.1)


def test_ein_prozent_schwelle_greift_ab_101_faellen():
    """Grenzwertprüfung der Arithmetik — synthetisch, nicht aus einem echten Log."""
    cases = {
        f"case{nummer}": [_event(f"case{nummer}", "A", 0), _event(f"case{nummer}", "B", 1)]
        for nummer in range(100)
    }
    cases["sonderfall"] = [_event("sonderfall", "A", 0), _event("sonderfall", "X", 1)]
    assert len(cases) == 101

    pfade = find_rare_paths(cases, threshold=0.01)
    assert [pfad.transition for pfad in pfade] == [("A", "X")]
    assert pfade[0].case_count == 1
    assert pfade[0].share == pytest.approx(1 / 101)


def test_bei_100_faellen_greift_die_schwelle_noch_nicht():
    cases = {
        f"case{nummer}": [_event(f"case{nummer}", "A", 0), _event(f"case{nummer}", "B", 1)]
        for nummer in range(99)
    }
    cases["sonderfall"] = [_event("sonderfall", "A", 0), _event("sonderfall", "X", 1)]
    assert len(cases) == 100
    assert find_rare_paths(cases, threshold=0.01) == []  # 1/100 = 1 % ist nicht < 1 %


def test_schwelle_ausserhalb_des_bereichs(ingest):
    with pytest.raises(ValueError):
        find_rare_paths(ingest.cases, threshold=1.5)


def test_leeres_log_hat_keine_seltenen_pfade():
    assert find_rare_paths({}) == []


def _event(case_id: str, activity: str, stunde: int) -> Event:
    return Event(
        case_id=case_id,
        activity=activity,
        timestamp=datetime(2024, 1, 1) + timedelta(hours=stunde),
        line_no=stunde + 2,
    )
