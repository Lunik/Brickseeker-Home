"""Weekly trends: a real drop is reported once, a junk quote never."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.models import CachedSet, CachedSetPrice, PriceHistoryEntry
from app.services.trends import price_drops


async def test_reports_a_retailer_drop_once_and_ignores_junk(session) -> None:  # noqa: ANN001
    now = datetime.now(UTC).replace(tzinfo=None)
    week_ago = now - timedelta(days=8)
    session.add(
        CachedSet(set_num="75257-1", name="Faucon", store_price_eur=53, store_availability="in stock")
    )
    current = {"legoStore": 53, "smythToys": 34, "joueclub": 41, "amazon": 50, "cultura": 0.99}
    previous = {"legoStore": 53, "smythToys": 39, "joueclub": 53, "amazon": 50}
    for source, amount in current.items():
        if source != "legoStore":
            session.add(CachedSetPrice(set_num="75257-1", source=source, amount=amount, fetched_at=now))
        session.add(PriceHistoryEntry(set_num="75257-1", source=source, amount=amount, fetched_at=now))
    for source, amount in previous.items():
        session.add(PriceHistoryEntry(set_num="75257-1", source=source, amount=amount, fetched_at=week_ago))
    await session.commit()

    drops = await price_drops(session)
    # lego.com is flat and Cultura at 0.99 € is rejected: only Smyths' 39 → 34 counts.
    assert [(d.set_num, d.before_eur, d.after_eur) for d in drops] == [("75257-1", 39, 34)]

    next_week = datetime.now(UTC) + timedelta(days=8)
    assert await price_drops(session, next_week) == []
