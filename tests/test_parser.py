"""Tests für Parser und Kategorisierung (ohne Home Assistant lauffähig)."""

from pathlib import Path
import sys
import types

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "rewe_ebon"
pkg = types.ModuleType("rewe_ebon")
pkg.__path__ = [str(ROOT)]
sys.modules.setdefault("rewe_ebon", pkg)

from rewe_ebon.categories import load_categorizer  # noqa: E402
from rewe_ebon.parser import parse_text  # noqa: E402

BON = """
       REWE Markt GmbH
            Musterstr. 1
           12345 Musterstadt
         UID Nr.: DE000000000
                                   EUR
BIO BANANE                       1,35 B
         0,898 kg x   1,50 EUR/kg
SPEISEQUARK                      1,58 B
             2 Stk x    0,79
LEERGUT                         -0,75 A
MINERALWASSER                    0,49 A
PFAND 0,25 EURO                  0,25 A *
ERDBEERJOGHURT                   2,00 B
RABATT 10%                      -0,20 B
KROMBACHER PILS                  0,99 A
 --------------------------------------
 SUMME                   EUR      5,71
 ======================================
 Geg. Mastercard         EUR      5,71
Datum:                        03.11.2026
Uhrzeit:                    18:24:10 Uhr
  03.11.2026     18:23     Bon-Nr.:4711
  Markt:1234     Kasse:2   Bed.:303030
"""


def test_parse_items_and_meta():
    r = parse_text(BON)
    assert r.total == 5.71
    assert r.bon_nr == "4711"
    assert r.market == "1234" and r.register == "2"
    assert r.timestamp == "2026-11-03T18:23:00"
    assert r.payment == "Mastercard"
    assert r.address == "Musterstr. 1, 12345 Musterstadt"
    names = [i.name for i in r.items]
    assert names[0] == "BIO BANANE" and r.items[0].unit == "kg" and r.items[0].amount == 0.898
    assert r.items[1].amount == 2 and r.items[1].unit == "Stk"
    assert round(sum(i.price for i in r.items), 2) == r.total
    kinds = {i.name: i.kind for i in r.items}
    assert kinds["LEERGUT"] == "pfand"
    assert kinds["PFAND 0,25 EURO"] == "pfand"
    assert kinds["RABATT 10%"] == "rabatt"


def test_categories_discount_inherits():
    r = parse_text(BON)
    cats = load_categorizer(None).categorize_items([i.__dict__ for i in r.items])
    by_name = dict(zip([i.name for i in r.items], cats))
    assert by_name["BIO BANANE"] == "Obst & Gemüse"
    assert by_name["SPEISEQUARK"] == "Milchprodukte & Eier"
    assert by_name["MINERALWASSER"] == "Getränke"
    assert by_name["LEERGUT"] == "Pfand"
    assert by_name["ERDBEERJOGHURT"] == "Milchprodukte & Eier"
    assert by_name["RABATT 10%"] == "Milchprodukte & Eier"  # Rabatt auf den Joghurt
    assert by_name["KROMBACHER PILS"] == "Alkohol"


def test_user_rules_win():
    c = load_categorizer(
        {"produkte": {"KROMBACHER PILS": "Party"}, "stichwoerter": {"Baby": ["HIPP"]}}
    )
    assert c.categorize("KROMBACHER PILS") == "Party"
    assert c.categorize("HIPP GLAESCHEN") == "Baby"
    assert "Party" in c.categories and c.categories[-1] == "Sonstiges"


def test_sample_pdf_if_present():
    """Optional: echten Bon unter tests/fixtures/bon.pdf ablegen."""
    pdf = Path(__file__).parent / "fixtures" / "bon.pdf"
    if not pdf.exists():
        return
    from rewe_ebon.parser import parse_pdf

    r = parse_pdf(pdf.read_bytes())
    assert round(sum(i.price for i in r.items), 2) == r.total
