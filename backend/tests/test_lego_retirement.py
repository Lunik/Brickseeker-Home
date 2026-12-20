"""The lego.com retirement date drawn on the price chart: read from Brickset, never a lie."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.services import collection_repo
from app.services.brickset import lego_retirement, parse_brickset_date

NOW = datetime(2026, 12, 20, tzinfo=UTC)


def day(year: int, month: int, dom: int) -> datetime:
    return datetime(year, month, dom, tzinfo=UTC)


def test_parses_every_form_brickset_may_send() -> None:
    assert parse_brickset_date("2025-12-31T00:00:00Z") == day(2025, 12, 31)
    assert parse_brickset_date("2025-12-31T00:00:00") == day(2025, 12, 31)
    assert parse_brickset_date("2025-12-31") == day(2025, 12, 31)
    assert parse_brickset_date("/Date(1767139200000)/") == day(2025, 12, 31)
    for junk in (None, "", "soon", 20251231, "2025-13-45"):
        assert parse_brickset_date(junk) is None


def test_exit_date_wins_and_can_be_announced() -> None:
    past = lego_retirement(day(2025, 12, 31), day(2025, 11, 2), still_on_sale=False, now=NOW)
    assert past is not None and past.date == day(2025, 12, 31) and not past.planned

    ahead = lego_retirement(day(2027, 6, 30), None, still_on_sale=True, now=NOW)
    assert ahead is not None and ahead.planned


def test_a_set_lego_com_still_sells_is_not_retired() -> None:
    # Brickset's date said "gone", lego.com sells it today: the retirement was pushed back.
    assert lego_retirement(day(2025, 12, 31), None, still_on_sale=True, now=NOW) is None
    assert lego_retirement(None, day(2025, 1, 2), still_on_sale=True, now=NOW) is None


def test_last_seen_only_counts_once_old_enough() -> None:
    # "Last seen" a week ago is what a set on sale looks like, not a retirement.
    assert lego_retirement(None, NOW - timedelta(days=7), still_on_sale=False, now=NOW) is None
    old = lego_retirement(None, day(2026, 3, 1), still_on_sale=False, now=NOW)
    assert old is not None and old.date == day(2026, 3, 1)
    assert lego_retirement(None, None, still_on_sale=False, now=NOW) is None


async def test_lookup_is_cached_even_without_a_date_and_purged_with_the_cache(session) -> None:  # noqa: ANN001
    assert collection_repo.is_retirement_stale(await collection_repo.set_retirement(session, "10307-1"))

    await collection_repo.save_retirement(session, "10307-1", None, None)
    row = await collection_repo.set_retirement(session, "10307-1")
    assert row is not None and not collection_repo.is_retirement_stale(row)

    await collection_repo.clear_cache(session)
    assert await collection_repo.set_retirement(session, "10307-1") is None
