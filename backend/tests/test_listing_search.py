from __future__ import annotations

from app.services.scraping.listing_search import listings_from_payload


def test_only_complete_euro_cards_become_listings() -> None:
    payload = [
        {"title": "LEGO 75192", "price": "650 €", "url": "https://x/1"},
        {"title": "", "price": "650 €", "url": None},
        {"title": "LEGO 75192", "price": "gratuit", "url": None},
        {"title": "LEGO 75192", "price": "£500", "url": None},
        "garbage",
        {"title": "LEGO 75192 bis", "price": "1 200,50 €"},
    ]
    listings = listings_from_payload(payload)
    assert [(item.title, item.amount) for item in listings] == [
        ("LEGO 75192", 650.0),
        ("LEGO 75192 bis", 1200.5),
    ]
    assert listings_from_payload({"not": "a list"}) == []


def test_vinted_accessible_title_is_cut_before_brand_condition_and_prices() -> None:
    payload = [
        {
            "title": "Lego 75192 État Neuf, marque: LEGO, état: Neuf sans étiquette, 600.00 €, 630.70 €",
            "price": "600,00 €",
            "url": "https://x/1",
        }
    ]
    assert [item.title for item in listings_from_payload(payload)] == ["Lego 75192 État Neuf"]


def test_vinted_condition_is_read_in_both_languages() -> None:
    payload = [
        {"title": "Lego 75192 Falcon, brand: LEGO, condition: Very good, size: One size, 600.00 €, 630.70 €",
         "price": "600,00 €", "url": "https://v/1"},
        {"title": "Lego 75192 Falcon, marque: LEGO, état: Neuf avec étiquette, taille: M, 800,00 €",
         "price": "800,00 €", "url": "https://v/2"},
    ]
    found = listings_from_payload(payload)
    assert [item.condition for item in found] == ["Very good", "Neuf avec étiquette"]
    assert found[0].title == "Lego 75192 Falcon"
