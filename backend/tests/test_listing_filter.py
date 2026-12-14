"""Every title here is the kind a real search for one set number returns."""

from __future__ import annotations

import pytest

from app.services.listing_filter import (
    Condition,
    Listing,
    aggregate_listings,
    has_set_number,
    is_not_the_set,
    listing_condition,
    says_lego,
)
from app.services.pricing import PriceSource

SOURCE = PriceSource.LEBONCOIN
NAME = "Millennium Falcon"


def listing(title: str, amount: float, url: str | None = None) -> Listing:
    return Listing(title=title, amount=amount, url=url or f"https://x/{abs(hash((title, amount)))}")


def aggregate(listings, store_price=None, name=NAME, digits="75192"):
    return aggregate_listings(listings, SOURCE, digits, name, store_price)


GENUINE = [
    listing("LEGO 75192 Millennium Falcon neuf scellé", 700),
    listing("Lego Star Wars 75192 Faucon Millenium complet", 640),
    listing("75192 lego millennium falcon", 660),
]


class TestNumber:
    @pytest.mark.parametrize(
        "title",
        ["LEGO 75192 Falcon", "lego-75192", "Falcon (75192)", "75192"],
    )
    def test_the_number_as_its_own_word(self, title: str) -> None:
        assert has_set_number(title, "75192")

    @pytest.mark.parametrize("title", ["LEGO 175192", "Réf 751920", "LEGO 1.75192"])
    def test_longer_numbers_are_not_the_set(self, title: str) -> None:
        assert not has_set_number(title, "75192")

    def test_a_piece_count_is_not_the_set(self) -> None:
        assert not has_set_number("Grand lot 1000 pièces", "1000")
        assert not has_set_number("Jouet de 2019 ans", "2019")

    def test_a_dash_variant_is_not_the_sealed_set(self) -> None:
        assert not has_set_number("Minifig 71049-5", "71049")


class TestSaysLego:
    def test_brand_is_enough(self) -> None:
        assert says_lego("Lego 75192", NAME)

    def test_the_set_name_is_enough_without_the_brand(self) -> None:
        assert says_lego("Millennium Falcon 75192", NAME)

    def test_number_alone_is_not(self) -> None:
        assert not says_lego("Jouet 75192 neuf", NAME)


class TestNotTheSet:
    @pytest.mark.parametrize(
        "title",
        [
            "LEGO 75192 pièces détachées",
            "Notice LEGO 75192 seule",
            "LEGO 75192 boîte vide",
            "Boîte vide Lego UCS Faulcon Millenium 75192",
            "[ÉCHANGE] LEGO Millennium Falcon 75192 + DeAgostini",
            "Carton seul LEGO 75192",
            "MOC compatible LEGO 75192",
            "Lot de 3 LEGO 75192",
            "Recherche LEGO 75192",
            "LEGO 75192 il manque des pièces",
            "Minifigure LEGO 75192 Han Solo",
            "Kit éclairage LED pour LEGO 75192",
            "Vitrine LEGO 75192",
            "Copie LEGO 75192",
            "LEGO 75192 réservé",
            "2 x LEGO 75192",
            # Real Vinted titles: the marketplace mixes French, Italian, Spanish and German.
            "Istruzioni Lego 75192 Millenium Falcon UCS",
            "Manual lego Milenium Falcon 75192",
            "Vertical Stand 100% Lego star wars 75192 Millennium Falcon",
            "Millennium Falcon Locandina pubblicitaria Lego 75192",
            "Lego Star Wars Ucs Millennium Falcon Mini Figuren 75192",
            "Publicité Lego star wars Falcon millenium 75192",
        ],
    )
    def test_other_product(self, title: str) -> None:
        assert is_not_the_set(title, NAME)

    @pytest.mark.parametrize(
        "title",
        [
            "LEGO Star Wars 75192 Millennium Falcon UCS – complet, avec boîte et notice",
            "LEGO Star Wars 75192 Millennium Falcon UCS - Neuf Scellé + Sur-carton",
            "Lego 75192 complet sans notice",
            "Lego 75192 neuf avec emballage d'origine",
        ],
    )
    def test_a_complete_set_is_not_its_own_accessory(self, title: str) -> None:
        # Real Leboncoin titles that an earlier version rejected for "notice" and "carton".
        assert not is_not_the_set(title, NAME)

    def test_genuine_titles_pass(self) -> None:
        for item in GENUINE:
            assert not is_not_the_set(item.title, NAME)

    def test_a_set_really_called_display_is_not_rejected(self) -> None:
        assert not is_not_the_set("LEGO 99999 Display Case Lego", "Display Case")
        assert is_not_the_set("LEGO 99999 Display Case + vitrine", "Display Case")


class TestAggregate:
    def test_median_of_genuine_listings(self) -> None:
        quote = aggregate(GENUINE)
        assert quote is not None
        assert quote.source is SOURCE
        assert quote.amount == 660
        assert (quote.min_amount, quote.max_amount, quote.lot_count) == (640, 700, 3)
        assert quote.title == "3 annonces, de 640 à 700 €"
        assert quote.source_url == GENUINE[1].url  # the cheapest one

    def test_fewer_than_three_is_no_price(self) -> None:
        assert aggregate(GENUINE[:2]) is None

    def test_noise_is_filtered_before_counting(self) -> None:
        noise = [
            listing("LEGO 75192 pièces détachées", 30),
            listing("Notice 75192", 5),
            listing("Recherche LEGO 75192", 1),
            listing("MOC compatible LEGO 75192", 90),
            listing("Jouet 75192 neuf", 50),
        ]
        quote = aggregate(GENUINE + noise)
        assert quote is not None and quote.lot_count == 3 and quote.amount == 660
        assert aggregate(noise) is None

    def test_noise_cannot_reach_the_count(self) -> None:
        two_real = GENUINE[:2]
        noise = [listing(f"LEGO 75192 lot {i}", 10) for i in range(5)]
        assert aggregate(two_real + noise) is None

    def test_extremes_are_trimmed(self) -> None:
        outliers = [listing("LEGO 75192 Falcon occasion", 99), listing("LEGO 75192 Falcon rare", 3000)]
        listings = [*GENUINE, *outliers]
        quote = aggregate(listings)
        assert quote is not None
        assert (quote.min_amount, quote.max_amount, quote.lot_count) == (640, 700, 3)

    def test_prices_far_below_lego_com_are_dropped(self) -> None:
        cheap = [listing(f"LEGO 75192 Falcon {i}", 20) for i in range(4)]
        assert aggregate(cheap, store_price=849.99) is None
        assert aggregate(cheap) is not None  # without a reference they agree with each other

    def test_the_same_listing_twice_counts_once(self) -> None:
        twice = [GENUINE[0], GENUINE[0], GENUINE[1]]
        assert aggregate(twice) is None
        reposted = [
            listing("LEGO 75192 Falcon", 650, "https://a/1"),
            listing("LEGO 75192 Falcon", 650, "https://a/2"),
            listing("LEGO 75192 Falcon", 650, "https://a/3"),
        ]
        assert aggregate(reposted) is None

    def test_implausible_amounts_are_ignored(self) -> None:
        bad = [listing(f"LEGO 75192 Falcon {i}", amount) for i, amount in enumerate((0, -5, 99999))]
        assert aggregate(bad) is None


class TestCondition:
    @pytest.mark.parametrize(
        ("field", "expected"),
        [
            ("New with tags", Condition.NEW),
            ("New without tags", Condition.NEW),
            ("Neuf avec étiquette", Condition.NEW),
            ("Neuf sans étiquette", Condition.NEW),
            ("Very good", Condition.USED),
            ("Good", Condition.USED),
            ("Très bon état", Condition.USED),
            ("Satisfaisant", Condition.USED),
        ],
    )
    def test_vinted_field_in_both_languages(self, field, expected) -> None:
        item = Listing("Lego 75192", 600, condition=field)
        assert listing_condition(item) is expected

    def test_a_used_field_does_not_override_a_sealed_title(self) -> None:
        item = Listing("Lego 75192 scellé", 600, condition="Very good")
        assert listing_condition(item) is Condition.NEW

    @pytest.mark.parametrize(
        ("title", "expected"),
        [
            ("Lego 75192 monté", Condition.USED),
            ("Lego 75192 - complet, avec boîte et notice", Condition.USED),
            ("Lego 75192 Neuf non scellé", Condition.USED),
            ("Lego 75192 neuf sous blister", Condition.NEW),
            ("Lego 75192 sealed", Condition.NEW),
            ("Lego 75192 UCS Millennium Falcon", Condition.UNKNOWN),
        ],
    )
    def test_title_only(self, title, expected) -> None:
        assert listing_condition(Listing(title, 600)) is expected

    def test_used_only_drops_sealed_and_silent_listings(self) -> None:
        mixed = [
            Listing("Lego 75192 neuf scellé", 800),
            Listing("Lego 75192 UCS", 700),
            Listing("Lego 75192 monté", 400),
            Listing("Lego 75192 occasion", 450),
            Listing("Lego 75192 complet avec notice", 500),
        ]
        from app.services.listing_filter import aggregate_listings

        quote = aggregate_listings(mixed, SOURCE, "75192", NAME, used_only=True)
        assert quote is not None
        assert (quote.amount, quote.lot_count) == (450, 3)
        assert quote.title == "3 annonces d'occasion, de 400 à 500 €"
        everything = aggregate_listings(mixed, SOURCE, "75192", NAME)
        assert everything is not None and everything.lot_count == 5
