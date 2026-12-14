"""Reads every listing card off a marketplace search page; `listing_filter` decides what they mean.

Unlike the shop scrapers there is no "first card that matches": a search for a set number returns
dozens of unrelated listings, so the page is only *read* here (title, price, link per card) and the
judgement lives in `listing_filter`, which is pure and tested without a browser.
"""

from __future__ import annotations

import json
import re

from ..listing_filter import Listing, aggregate_listings
from ..pricing import PriceQuote, PriceSource, set_digits
from ..rebrickable import LegoSet
from .browser import ScrapeNotFound, load_and_extract, parse_amount, parse_currency

#: Cards beyond this are far down the relevance order, where the number is rarely still the topic.
MAX_CARDS = 60


def _readiness_js(card_selector: str, no_result_pattern: str) -> str:
    return f"""
(() => {{
  const text = document.body ? document.body.innerText : '';
  if (/{no_result_pattern}/i.test(text)) return true;
  return document.querySelectorAll({json.dumps(card_selector)}).length > 0;
}})()
"""


def _extract_js(
    card_selector: str,
    title_selector: str,
    price_selector: str,
    no_result_pattern: str,
    title_attribute: str | None = None,
    price_match: str | None = None,
) -> str:
    return f"""
(() => {{
  const text = document.body ? document.body.innerText : '';
  if (/{no_result_pattern}/i.test(text)) return JSON.stringify([]);
  const cards = Array.from(document.querySelectorAll({json.dumps(card_selector)})).slice(0, {MAX_CARDS});
  const titleAttribute = {json.dumps(title_attribute)};
  const priceMatch = {json.dumps(price_match)};
  const read = (card, selector, attribute, match) => {{
    // No selector but an attribute: the card itself carries it (Leboncoin's `aria-label`).
    let element = selector ? card.querySelector(selector) : (attribute ? card : null);
    if (selector && match) {{
      const pattern = new RegExp(match, 'i');
      element = Array.from(card.querySelectorAll(selector))
        .find((candidate) => pattern.test((candidate.textContent || '').trim())) || null;
    }}
    if (!element) return '';
    const raw = attribute ? (element.getAttribute(attribute) || '') : (element.textContent || '');
    return raw.replace(/\\s+/g, ' ').trim();
  }};
  return JSON.stringify(cards.map((card) => {{
    const link = card.matches('a[href]') ? card : card.querySelector('a[href]');
    return {{
      title: read(card, {json.dumps(title_selector)}, titleAttribute, null),
      price: read(card, {json.dumps(price_selector)}, null, priceMatch),
      url: link ? link.href : null,
    }};
  }}));
}})()
"""


#: Vinted's accessible title is the whole card read out ("Lego 75192, marque: LEGO, état: Très bon
#: état, taille: …, 600.00 €"), in the language of the browser ("brand: …, condition: Very good").
#: The brand, the condition and the prices after it are not the seller's title, and a price or a size
#: in there could even contain the set number. The condition is kept: it is what tells a sealed set
#: from a used one.
_ACCESSIBLE_SUFFIX = re.compile(r",\s*(?:marque|brand)\s*:.*$", re.IGNORECASE)
_CONDITION = re.compile(
    r"(?:\b[ée]tat|\bcondition)\s*:\s*(?P<value>[^,]+?)\s*(?:,\s*(?:taille|size)\s*:|,\s*\d|$)",
    re.IGNORECASE,
)


def listings_from_payload(payload: object) -> list[Listing]:
    """Cards that carry both a title and a readable price. Anything else is dropped here, so the
    filter only ever sees complete listings."""
    if not isinstance(payload, list):
        return []
    listings: list[Listing] = []
    for card in payload:
        if not isinstance(card, dict):
            continue
        title, price, url = card.get("title"), card.get("price"), card.get("url")
        if not isinstance(title, str) or not title.strip() or not isinstance(price, str):
            continue
        # A listing priced in another currency would be compared to euros: leave it out.
        if parse_currency(price) != "EUR":
            continue
        amount = parse_amount(price)
        if amount is None:
            continue
        link = url if isinstance(url, str) else None
        clean = _ACCESSIBLE_SUFFIX.sub("", title).strip()
        found = _CONDITION.search(title)
        condition = found.group("value").strip() if found else None
        if clean:
            listings.append(Listing(title=clean, amount=amount, url=link, condition=condition))
    return listings


async def fetch_listing_quote(
    *,
    lego_set: LegoSet,
    source: PriceSource,
    search_url: str,
    card_selector: str,
    title_selector: str,
    price_selector: str,
    no_result_pattern: str,
    title_attribute: str | None = None,
    price_match: str | None = None,
) -> PriceQuote | None:
    digits = set_digits(lego_set.set_num)
    try:
        raw = await load_and_extract(
            search_url,
            readiness_js=_readiness_js(card_selector, no_result_pattern),
            extract_js=_extract_js(
                card_selector, title_selector, price_selector, no_result_pattern, title_attribute, price_match
            ),
            retry_empty_extraction=True,
        )
    except ScrapeNotFound:
        return None
    try:
        payload = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    # These two are second-hand sources: a sealed set belongs to the shops, not to them.
    return aggregate_listings(
        listings_from_payload(payload), source, digits, lego_set.name, used_only=True
    )
