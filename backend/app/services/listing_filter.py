"""Turns a marketplace search page into one price, or into nothing. Pure, like `pricing.py`: no
database, no network.

Leboncoin and Vinted are searched by number alone, and a number is the one thing every listing
about a set shares: spare parts, the instructions, an empty box, a "compatible" knock-off, a lot of
three, someone *looking for* the set, a figure from it. The first listing read is therefore never
the price. This keeps the listings that really are the set, and only quotes them when enough
independent ones agree.

Nothing here knows which site a listing came from: scrapers extract `Listing`s, this judges them.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from statistics import median

from .pricing import PriceQuote, PriceSource

#: One listing alone *is* the price; the same reason a market price needs three sales.
MINIMUM_LISTINGS = 3
#: No standard LEGO set costs this much; above it the extractor read something that isn't a price.
PLAUSIBLE_MAX_AMOUNT = 5000.0
#: Under this share of lego.com's price a listing is a deposit, a decoy or the parts, not the set.
MINIMUM_RATIO_TO_STORE = 0.25
#: Against the other listings' median: far below is a deposit or parts, far above a bundle.
LOW_OUTLIER_RATIO = 0.4
HIGH_OUTLIER_RATIO = 2.5

#: Words after a number that make it a count or a date, not a set number (`2019`, `1000 pièces`).
_COUNT_UNIT = re.compile(r"^\s*(?:pi[eè]ces?|pcs?|pieces?|ans?|€|eur|euros?|g|kg|cm|mm|x\b)", re.I)

#: What a title says when it is not selling this one set, complete. Same idea as
#: `quote_assessment._OTHER_PRODUCT`, which is about shops; peers add the ways individuals sell.
_NOT_THE_SET = re.compile(
    r"(?<!\w)(?:"
    # spare parts, lots and bundles
    r"pi[eè]ces? d[ée]tach[ée]es?|vrac|en vrac|briques? seules?|lot(?:s)? de|lot|x ?[2-9]|[2-9] ?x"
    r"|[2-9] sets?|plusieurs sets?|bundle|collection compl[èe]te|s[ée]rie compl[èe]te"
    # paper and packaging, *sold alone*: "avec boîte et notice" / "sur-carton" describe a complete set
    r"|(?<!avec )(?<!et )(?<!sans )(?<!\+ )(?<!\+)(?:notices?|manuels?|manual|instructions?|mode d'emploi"
    r"|istruzioni|instrucciones|anleitung(?:en)?|bauanleitung|handbuch|bedienungsanleitung)"
    r"|bo[iî]te vide|bo[iî]te seule|carton (?:vide|seul)|emballage (?:vide|seul)|vide"
    r"|stickers?|autocollants?|planche|locandina|poster|affiche|publicit[ée]|pubblicitaria"
    # a part of it, or something built around it
    r"|minifigs?|minifigures?|figurines?|figures?|mini[- ]?fig|figuren|figuras?|figurine"
    r"|stand|supports?|presentoir|pr[ée]sentoir"
    r"|moc|compatible|custom|personnalis[ée]e?|type lego|style lego|ersatz"
    r"|display|vitrine|socle|[ée]clairage|lighting|led|light kit"
    # not the real thing
    r"|copie|r[ée]plique|clone|contrefa[cç]on|bootleg|imitation|fake|faux"
    # not complete
    r"|incomplet|incompl[èe]te|il manque|manque|pour pi[eè]ces|pour pieces|pi[eè]ces manquantes"
    # not for sale
    r"|recherche|cherche|achète|achete|rach[eè]te|[ée]change|[ée]changerais|wanted|r[ée]serv[ée]|vendu|sold"
    # other products that mention the number
    r"|porte[- ]cl(?:é|e|ef)s?|key ?chains?|key ?rings?|livres?|books?|magazines?|puzzles?"
    r"|montres?|r[ée]veils?"
    r")(?!\w)",
    re.IGNORECASE,
)


class Condition(StrEnum):
    NEW = "new"
    USED = "used"
    UNKNOWN = "unknown"


@dataclass(slots=True, frozen=True)
class Listing:
    title: str
    amount: float
    url: str | None = None
    #: The site's own condition field when it has one (Vinted: "Very good", "Neuf avec étiquette").
    condition: str | None = None


#: Vinted's condition field, in French and in English (the UI language follows the browser).
#: New is tested first: "New with tags" contains nothing used, but "Neuf sans étiquette" is not "bon état".
_FIELD_NEW = re.compile(r"\bneuf\b|\bnew\b", re.IGNORECASE)
_FIELD_USED = re.compile(
    r"tr[eè]s bon [ée]tat|bon [ée]tat|satisfaisant|very good|\bgood\b|satisfactory", re.IGNORECASE
)
#: A title that says the box was opened, whatever else it says ("neuf non scellé" is not sealed).
_TITLE_UNSEALED = re.compile(
    r"non[- ]scell|d[ée]j[àa] ouvert|\bouvert|unsealed|opened|sans blister|comme neuf|quasi neuf"
    r"|presque neuf|[ée]tat neuf correct",
    re.IGNORECASE,
)
_TITLE_SEALED = re.compile(
    r"scell|sealed|blister|misb|bnib|\bnib\b|jamais ouvert|non ouvert|\bneuf\b|\bneuve\b|nouveau|\bnew\b",
    re.IGNORECASE,
)
_TITLE_USED = re.compile(
    r"mont[ée]e?s?\b|assembl|construit|d'occasion|occasion|\bused\b|\bbuilt\b|bon [ée]tat|utilis[ée]"
    r"|compl[eè]te?\b|avec notice|avec bo[iî]te",
    re.IGNORECASE,
)


def listing_condition(listing: Listing) -> Condition:
    """Sealed, used, or not said. `UNKNOWN` is its own answer: a title that says nothing about the
    state is most often a sealed set (on a real Leboncoin search, 15 of 30 said nothing and sat at
    650–780 €), so it is never counted as used.

    The site's own field wins when it has one. A used field over a title that says "scellé" is a
    contradiction, and the sealed reading is kept.
    """
    title = listing.title
    field = listing.condition or ""
    if field:
        if _FIELD_NEW.search(field):
            return Condition.NEW
        if _FIELD_USED.search(field):
            contradicted = _TITLE_SEALED.search(title) and not _TITLE_UNSEALED.search(title)
            return Condition.NEW if contradicted else Condition.USED
    if _TITLE_UNSEALED.search(title):
        return Condition.USED
    if _TITLE_SEALED.search(title):
        return Condition.NEW
    if _TITLE_USED.search(title):
        return Condition.USED
    return Condition.UNKNOWN


def _fold(text: str) -> str:
    """Lower-case without accents: titles are typed in a hurry and set names are not."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _fold(text))


def has_set_number(title: str, digits: str) -> bool:
    """The number as its own word. Not `175192`, not `75192-2`, and not `2019 pièces`: a small
    number is as likely a piece count or a year as it is a set."""
    for match in re.finditer(rf"(?<![\d.,/]){re.escape(digits)}(?![\d])", title):
        after = title[match.end() :]
        # A dash glued to more digits is a variant (`71049-5`), never the sealed set.
        if re.match(r"-\d", after):
            continue
        if _COUNT_UNIT.match(after):
            continue
        return True
    return False


def _name_words(set_name: str) -> list[str]:
    return [word for word in _tokens(set_name) if len(word) > 2 and not word.isdigit()]


def says_lego(title: str, set_name: str) -> bool:
    """A listing that never says LEGO must at least name the set. The number alone is also a postcode,
    a phone number or another toy's reference."""
    folded = _fold(title)
    if "lego" in folded:
        return True
    words = _name_words(set_name)
    if not words:
        return False
    present = set(_tokens(title))
    return sum(word in present for word in words) * 2 >= len(words)


def is_not_the_set(title: str, set_name: str = "") -> bool:
    """A set really called "Display" or "Book" is not rejected for saying so, which is why the set's
    own words are blanked before the title is read."""
    cleaned = title
    for word in set(re.findall(r"\w+", set_name)):
        if len(word) > 2:
            cleaned = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", " ", cleaned, flags=re.IGNORECASE)
    return _NOT_THE_SET.search(cleaned) is not None


def is_this_set(listing: Listing, digits: str, set_name: str = "") -> bool:
    title = listing.title
    return (
        has_set_number(title, digits)
        and says_lego(title, set_name)
        and not is_not_the_set(title, set_name)
    )


def _dedupe(listings: Iterable[Listing]) -> list[Listing]:
    seen_urls: set[str] = set()
    seen_content: set[tuple[str, float]] = set()
    kept: list[Listing] = []
    for listing in listings:
        content = (" ".join(_tokens(listing.title)), round(listing.amount, 2))
        if (listing.url and listing.url in seen_urls) or content in seen_content:
            continue
        if listing.url:
            seen_urls.add(listing.url)
        seen_content.add(content)
        kept.append(listing)
    return kept


def _trim_outliers(listings: list[Listing]) -> list[Listing]:
    """One pass only: trimming again would keep peeling until the set agrees with itself."""
    centre = median(item.amount for item in listings)
    return [
        item
        for item in listings
        if centre * LOW_OUTLIER_RATIO <= item.amount <= centre * HIGH_OUTLIER_RATIO
    ]


def accepted_listings(
    listings: Iterable[Listing],
    digits: str,
    set_name: str = "",
    store_price: float | None = None,
    used_only: bool = False,
) -> list[Listing]:
    plausible = [
        item
        for item in listings
        if 0 < item.amount <= PLAUSIBLE_MAX_AMOUNT
        and (not store_price or item.amount >= store_price * MINIMUM_RATIO_TO_STORE)
        and is_this_set(item, digits, set_name)
        and (not used_only or listing_condition(item) is Condition.USED)
    ]
    unique = _dedupe(plausible)
    if len(unique) < MINIMUM_LISTINGS:
        return []
    return _trim_outliers(unique)


def aggregate_listings(
    listings: Iterable[Listing],
    source: PriceSource,
    digits: str,
    set_name: str = "",
    store_price: float | None = None,
    currency: str = "EUR",
    used_only: bool = False,
) -> PriceQuote | None:
    """The median of the listings that really are this set, or `None` when fewer than three are.

    `amount` is the median — a single odd listing cannot move it — and the range and the count ride
    along so the set sheet can show how far apart the sellers are.
    """
    kept = accepted_listings(listings, digits, set_name, store_price, used_only)
    if len(kept) < MINIMUM_LISTINGS:
        return None
    amounts = sorted(item.amount for item in kept)
    low, high = amounts[0], amounts[-1]
    cheapest = min(kept, key=lambda item: item.amount)
    kind = " d'occasion" if used_only else ""
    return PriceQuote(
        source=source,
        amount=round(float(median(amounts)), 2),
        currency=currency,
        source_url=cheapest.url,
        fetched_at=datetime.now(UTC),
        min_amount=low,
        max_amount=high,
        lot_count=len(kept),
        title=f"{len(kept)} annonces{kind}, de {low:g} à {high:g} €",
    )
