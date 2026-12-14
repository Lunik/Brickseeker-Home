"""Leboncoin: the median of what individuals ask for a set, never one listing.

Verified against the live site (December 2026) once a human had passed DataDome in a headed
browser; the markup differs from what was first assumed:

* a card is `<article aria-label="{listing title}">` wrapping `div[data-qa-id=aditem_container]`;
  the container is not a link, so it cannot be the card selector;
* the seller's price is the `<p>` reading `Prix: 800 €`. The bare `800 €` span beside it has no
  stable hook, and `dès 801,99 €` is the price with the buyer's protection fee — not read.

Leboncoin sits behind DataDome, which serves headless Chromium a terminal page: a block surfaces as
`ScrapeBlocked` and joins the usual CAPTCHA flow, which refuses it (`InteractiveChallengeUnavailable`)
when there is no slider to solve. The category is "Jeux & Jouets" to keep out the cars and flats that
happen to carry the same digits.
"""

from __future__ import annotations

from urllib.parse import quote_plus

from ..pricing import PriceQuote, PriceSource, set_digits
from ..rebrickable import LegoSet
from .listing_search import fetch_listing_quote

_CARD_SELECTOR = "article[aria-label]"
# No selector: the title is the card's own `aria-label`.
_TITLE_SELECTOR = ""
_TITLE_ATTRIBUTE = "aria-label"
_PRICE_SELECTOR = "p"
_PRICE_MATCH = r"^Prix\s*:"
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
        title_attribute=_TITLE_ATTRIBUTE,
        price_match=_PRICE_MATCH,
    )
