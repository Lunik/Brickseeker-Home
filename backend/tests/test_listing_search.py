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
