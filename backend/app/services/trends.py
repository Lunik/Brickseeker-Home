"""Weekly price trends: which sets got noticeably cheaper since last week.

Just before the digest, every gift-list set is refreshed once (all sources, in series): those are
the sets the user wants to buy, and a set nobody reopened would otherwise never show a trend. This
is a weekly pass, separate from the alert watch, whose scope stays the sets carrying an alert.

Both sides go through `resolve_wishlist_price_detailed`, the "cheapest place to buy it new" chain:
lego.com is flat for the life of a set, so a chain that reads it first would never see a retailer
drop. The past side keeps only the sources usable **today**: history stores every reading, junk
included (Cultura at 0.99 €), and a junk reading would otherwise show up as a drop.

The lookback equals the cadence, so a drop is reported exactly once: next week's past reading
already includes it.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import CachedSet, PriceHistoryEntry
from . import collection_repo, notifications, prices
from .price_updater import price_updater
from .pricing import (
    LEGO_STORE_HISTORY_SOURCE,
    ListCondition,
    PriceQuote,
    StoreAvailability,
    resolve_wishlist_price_detailed,
)

logger = logging.getLogger(__name__)

TREND_LOOKBACK = timedelta(days=7)
MIN_DROP_PERCENT = 10
#: Lines listed in the notification body; the rest is summed up as "et N autres".
MAX_LISTED = 5


@dataclass(slots=True, frozen=True)
class PriceDrop:
    set_num: str
    name: str
    before_eur: float
    after_eur: float

    @property
    def percent(self) -> int:
        return round((self.before_eur - self.after_eur) / self.before_eur * 100)


def best_new_price(store_price_eur: float | None, retired: bool, quotes: list[PriceQuote]) -> float | None:
    resolved = resolve_wishlist_price_detailed(None if retired else store_price_eur, quotes)
    if resolved is None or resolved[1] is not ListCondition.NEW:
        return None
    return resolved[0]


def find_drop(
    set_num: str,
    name: str,
    store_now: float | None,
    store_then: float | None,
    retired: bool,
    quotes_now: list[PriceQuote],
    amounts_then: dict[str, float],
) -> PriceDrop | None:
    """`amounts_then` maps a `PriceSource` value to its reading as of the lookback date."""
    quotes_then = [
        PriceQuote(source=quote.source, amount=amounts_then[quote.source.value])
        for quote in quotes_now
        if quote.source.value in amounts_then
    ]
    after = best_new_price(store_now, retired, quotes_now)
    before = best_new_price(store_then, retired, quotes_then)
    if after is None or before is None or before <= 0:
        return None
    drop = PriceDrop(set_num, name, before, after)
    return drop if drop.percent >= MIN_DROP_PERCENT else None


async def _readings_as_of(session: AsyncSession, cutoff: datetime) -> dict[str, dict[str, float]]:
    """Latest reading per (set, source) at or before `cutoff`."""
    rows = await session.execute(
        select(PriceHistoryEntry)
        .where(PriceHistoryEntry.fetched_at <= cutoff.replace(tzinfo=None))
        .order_by(PriceHistoryEntry.fetched_at)
    )
    readings: dict[str, dict[str, float]] = {}
    for row in rows.scalars():
        readings.setdefault(row.set_num, {})[row.source] = row.amount
    return readings


async def price_drops(session: AsyncSession, now: datetime | None = None) -> list[PriceDrop]:
    then = await _readings_as_of(session, (now or datetime.now(UTC)) - TREND_LOOKBACK)
    quotes = await collection_repo.all_cached_prices(session)
    cached_sets = (await session.execute(select(CachedSet))).scalars().all()

    drops: list[PriceDrop] = []
    for cached in cached_sets:
        amounts_then = then.get(cached.set_num)
        if not amounts_then:
            continue
        drop = find_drop(
            cached.set_num,
            cached.name,
            cached.store_price_eur,
            amounts_then.get(LEGO_STORE_HISTORY_SOURCE),
            StoreAvailability.from_raw(cached.store_availability) is StoreAvailability.RETIRED,
            quotes.get(cached.set_num, []),
            amounts_then,
        )
        if drop:
            drops.append(drop)
    return sorted(drops, key=lambda drop: drop.percent, reverse=True)


async def refresh_wishlist(session: AsyncSession) -> int:
    """Every source for every gift-list set, strictly one after the other — the same politeness as
    the manual batch. No `on_captcha`: a blocked source is marked and skipped, never interactive.
    Skipped entirely while a manual batch runs, which would otherwise put two Chromium loops on the
    same sites at once."""
    if price_updater.state.get("isRunning"):
        logger.info("Lot manuel en cours, actualisation de la liste cadeaux sautée")
        return 0
    refreshed = 0
    for row in await collection_repo.wishlist_sets(session):
        try:
            await prices.refresh_set_prices(session, collection_repo.to_lego_set(row), reconcile=False)
            refreshed += 1
        except Exception:  # noqa: BLE001 - one set failing must not cancel the digest
            logger.warning("Échec du rafraîchissement de %s", row.set_num, exc_info=True)
        await asyncio.sleep(settings.scrape_delay_between_sets)
    return refreshed


async def notify_weekly_trends(session: AsyncSession) -> int:
    await refresh_wishlist(session)
    drops = await price_drops(session)
    if not drops:
        return 0
    lines = [
        f"{drop.set_num} {drop.name} : −{drop.percent} % ({drop.before_eur:.2f} → {drop.after_eur:.2f} €)"
        for drop in drops[:MAX_LISTED]
    ]
    if len(drops) > MAX_LISTED:
        lines.append(f"et {len(drops) - MAX_LISTED} autre(s)")
    await notifications.notify(
        session,
        kind="priceTrend",
        title=f"Tendances : {len(drops)} set(s) en baisse cette semaine",
        body="\n".join(lines),
        set_num=drops[0].set_num if len(drops) == 1 else None,
    )
    return len(drops)
