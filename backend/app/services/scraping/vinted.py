"""Vinted: the median of what individuals ask for a set, never one listing.

**Selectors not yet verified against the live site** — written from the markup as last seen, with
no network to probe it from. Confirm on a real search before trusting a quote.

The price on a card is the item's own; Vinted adds its buyer-protection fee at checkout and that is
not part of what the seller asks, so it is not read.
"""

from __future__ import annotations

from urllib.parse import quote_plus

from ..pricing import PriceQuote, PriceSource, set_digits
from ..rebrickable import LegoSet
from .listing_search import fetch_listing_quote

# The title and price inside a card carry the card's id plus `--…`: without the `:not`, they would be
# read as cards too and eat `MAX_CARDS` three to one.
_CARD_SELECTOR = '[data-testid^="product-item-id-"]:not([data-testid*="--"])'
_TITLE_SELECTOR = '[data-testid$="--description-title"]'
_PRICE_SELECTOR = '[data-testid$="--price-text"]'
_NO_RESULT_PATTERN = "aucun article|aucun r\\u00e9sultat|0 r\\u00e9sultat"


async def fetch_price(lego_set: LegoSet) -> PriceQuote | None:
    digits = set_digits(lego_set.set_num)
    url = f"https://www.vinted.fr/catalog?search_text={quote_plus(f'LEGO {digits}')}&order=relevance"
    return await fetch_listing_quote(
        lego_set=lego_set,
        source=PriceSource.VINTED,
        search_url=url,
        card_selector=_CARD_SELECTOR,
        title_selector=_TITLE_SELECTOR,
        price_selector=_PRICE_SELECTOR,
        no_result_pattern=_NO_RESULT_PATTERN,
    )
