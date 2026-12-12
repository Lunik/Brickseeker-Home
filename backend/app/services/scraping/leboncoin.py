"""Leboncoin: the median of what individuals ask for a set, never one listing.

**Selectors not verified against the live site**: DataDome blocks headless Chromium on the search
page (`ScrapeBlocked`), so they are the markup as last seen. Vinted's turned out wrong on first
contact with the real page — confirm these on a real, unblocked search before trusting a quote.

Leboncoin sits behind DataDome; a block surfaces as `ScrapeBlocked` and joins the usual CAPTCHA
flow. The category is "Jeux & Jouets" (`category=...`) to keep out the cars and flats that happen to
carry the same digits.
"""

from __future__ import annotations

from urllib.parse import quote_plus

from ..pricing import PriceQuote, PriceSource, set_digits
from ..rebrickable import LegoSet
from .listing_search import fetch_listing_quote

_CARD_SELECTOR = 'a[data-qa-id="aditem_container"]'
_TITLE_SELECTOR = '[data-qa-id="aditem_title"]'
_PRICE_SELECTOR = '[data-qa-id="aditem_price"]'
_NO_RESULT_PATTERN = "aucune annonce|0 annonce|pas de r\\u00e9sultat"
#: Leboncoin's "Jeux & Jouets".
_CATEGORY = "41"


async def fetch_price(lego_set: LegoSet) -> PriceQuote | None:
    digits = set_digits(lego_set.set_num)
    url = f"https://www.leboncoin.fr/recherche?category={_CATEGORY}&text={quote_plus(f'LEGO {digits}')}"
    return await fetch_listing_quote(
        lego_set=lego_set,
        source=PriceSource.LEBONCOIN,
        search_url=url,
        card_selector=_CARD_SELECTOR,
        title_selector=_TITLE_SELECTOR,
        price_selector=_PRICE_SELECTOR,
        no_result_pattern=_NO_RESULT_PATTERN,
    )
