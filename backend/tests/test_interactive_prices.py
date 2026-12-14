from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from playwright.async_api import Error as PlaywrightError

from app.services import interactive_prices
from app.services.interactive_prices import (
    CaptchaSession,
    InteractiveOperation,
    InteractivePriceManager,
)
from app.services.rebrickable import LegoSet
from app.services.scraping.browser import ScrapeBlocked


@asynccontextmanager
async def _session_scope():
    yield None


def _page() -> MagicMock:
    page = MagicMock()
    page.title = AsyncMock(return_value="CAPTCHA")
    page.screenshot = AsyncMock(return_value=b"jpeg")
    page.mouse.move = AsyncMock()
    page.mouse.down = AsyncMock()
    page.mouse.up = AsyncMock()
    page.mouse.wheel = AsyncMock()
    page.keyboard.insert_text = AsyncMock()
    page.keyboard.press = AsyncMock()
    return page


@pytest.mark.asyncio
async def test_explicit_refresh_retries_a_blocked_source_before_requesting_captcha() -> None:
    manager = InteractivePriceManager()
    page = _page()
    lego_set = LegoSet("76924-1", "Mercedes", 2024, 1, 808, None, None)

    async def initial_refresh(_session, _target, **kwargs):
        kwargs["on_captcha"](
            "kingJouet",
            ScrapeBlocked("DataDome CAPTCHA", "https://www.king-jouet.com/search"),
        )
        return {}

    retry_attempts = 0

    async def retry_refresh(_session, _target, source, **kwargs):
        nonlocal retry_attempts
        retry_attempts += 1
        kwargs["on_progress"](source, "started")
        if retry_attempts <= 2:
            kwargs["on_captcha"](
                source,
                ScrapeBlocked("DataDome CAPTCHA", "https://www.king-jouet.com/search"),
            )
            return None
        kwargs["on_progress"](source, "completed")
        return None

    with (
        patch.object(manager, "_lego_set", new=AsyncMock(return_value=lego_set)),
        patch.object(manager, "_save_cookies", new=AsyncMock()) as save_cookies,
        patch.object(
            interactive_prices,
            "session_scope",
            _session_scope,
        ),
        patch.object(
            interactive_prices.prices,
            "is_background_refreshing",
            return_value=False,
        ),
        patch.object(
            interactive_prices.prices,
            "refresh_set_prices",
            side_effect=initial_refresh,
        ),
        patch.object(
            interactive_prices.prices,
            "refresh_retail_source",
            side_effect=retry_refresh,
        ) as retry_source,
        patch.object(
            interactive_prices.browser,
            "open_interactive_page",
            new=AsyncMock(return_value=page),
        ),
        patch.object(
            interactive_prices.browser,
            "cookies_for_url",
            new=AsyncMock(return_value=[{"name": "datadome", "domain": ".king-jouet.com"}]),
        ),
        patch.object(
            interactive_prices.browser,
            "close_interactive_page",
            new=AsyncMock(),
        ),
        patch.object(interactive_prices.prices, "clear_captcha_requirement"),
        patch.object(interactive_prices, "_AUTOMATIC_CAPTCHA_RETRY_DELAY_SECONDS", 0),
    ):
        started = manager.start(lego_set.set_num)
        operation_id = str(started["operationId"])
        for _ in range(20):
            state = manager.state(operation_id)
            if state["status"] == "captchaRequired":
                break
            await asyncio.sleep(0)
        else:
            pytest.fail("CAPTCHA state was never published")

        assert retry_source.await_count == 2
        challenge = state["challenge"]
        assert isinstance(challenge, dict)
        manager.resolve_challenge(str(challenge["challengeId"]), "continue")

        operation = manager._operations[operation_id]
        assert operation.task is not None
        await operation.task

    assert manager.state(operation_id)["status"] == "completed"
    assert manager.state(operation_id)["captchaRequiredSources"] == []
    assert manager.state(operation_id)["resolvedSources"] == ["kingJouet"]
    assert retry_source.await_count == 3
    save_cookies.assert_awaited_once()


@pytest.mark.asyncio
async def test_cancelling_an_open_captcha_marks_its_operation_cancelled() -> None:
    manager = InteractivePriceManager()
    page = _page()
    lego_set = LegoSet("76924-1", "Mercedes", 2024, 1, 808, None, None)

    async def blocked_refresh(_session, _target, *args, **kwargs):
        kwargs["on_captcha"](
            "kingJouet",
            ScrapeBlocked("DataDome CAPTCHA", "https://www.king-jouet.com/search"),
        )
        return None

    with (
        patch.object(manager, "_lego_set", new=AsyncMock(return_value=lego_set)),
        patch.object(interactive_prices, "session_scope", _session_scope),
        patch.object(
            interactive_prices.prices,
            "is_background_refreshing",
            return_value=False,
        ),
        patch.object(
            interactive_prices.prices,
            "refresh_set_prices",
            side_effect=blocked_refresh,
        ),
        patch.object(
            interactive_prices.prices,
            "refresh_retail_source",
            side_effect=blocked_refresh,
        ),
        patch.object(
            interactive_prices.browser,
            "open_interactive_page",
            new=AsyncMock(return_value=page),
        ),
        patch.object(
            interactive_prices.browser,
            "close_interactive_page",
            new=AsyncMock(),
        ) as close_page,
        patch.object(interactive_prices, "_AUTOMATIC_CAPTCHA_RETRY_DELAY_SECONDS", 0),
    ):
        operation_id = str(manager.start(lego_set.set_num)["operationId"])
        for _ in range(20):
            if manager.state(operation_id)["status"] == "captchaRequired":
                break
            await asyncio.sleep(0)
        else:
            pytest.fail("CAPTCHA state was never published")

        await manager.cancel(operation_id)

    assert manager.state(operation_id)["status"] == "cancelled"
    close_page.assert_awaited_once_with(page)


def test_interactive_operation_exposes_only_currently_loading_sources() -> None:
    now = datetime.now(UTC)
    operation = InteractiveOperation("operation", "76924-1", "running", now, now)

    operation.record_source_progress("kingJouet", "started")
    operation.record_source_progress("bricklink", "started")
    assert operation.as_dict(None)["activeSources"] == ["kingJouet", "bricklink"]

    operation.record_source_progress("kingJouet", "captcha_required")
    operation.record_source_progress("bricklink", "completed")
    assert operation.as_dict(None)["activeSources"] == []


@pytest.mark.asyncio
async def test_captcha_viewer_forwards_frame_pointer_keyboard_and_wheel() -> None:
    manager = InteractivePriceManager()
    page = _page()
    now = datetime.now(UTC)
    operation = InteractiveOperation("operation", "76924-1", "captchaRequired", now, now)
    challenge = CaptchaSession(
        id="challenge",
        operation_id=operation.id,
        source="kingJouet",
        source_url="https://www.king-jouet.com/search",
        reason="DataDome CAPTCHA",
        page=page,
        created_at=now,
        expires_at=now + timedelta(minutes=5),
    )
    manager._operations[operation.id] = operation
    manager._challenges[challenge.id] = challenge

    assert await manager.frame(challenge.id) == b"jpeg"
    await manager.pointer(challenge.id, "down", 100, 200, "left")
    await manager.pointer(challenge.id, "move", 140, 200, "left")
    await manager.pointer(challenge.id, "up", 180, 200, "left")
    await manager.wheel(challenge.id, 0, 300)
    await manager.key(challenge.id, None, "123456")
    await manager.key(challenge.id, "Enter", None)

    page.mouse.down.assert_awaited_once_with(button="left")
    page.mouse.up.assert_awaited_once_with(button="left")
    page.mouse.wheel.assert_awaited_once_with(0, 300)
    page.keyboard.insert_text.assert_awaited_once_with("123456")
    page.keyboard.press.assert_awaited_once_with("Enter")


@pytest.mark.asyncio
async def test_challenge_reload_does_not_make_session_look_expired() -> None:
    manager = InteractivePriceManager()
    page = _page()
    page.title = AsyncMock(side_effect=PlaywrightError("context destroyed"))
    now = datetime.now(UTC)
    challenge = CaptchaSession(
        id="challenge",
        operation_id="operation",
        source="kingJouet",
        source_url="https://www.king-jouet.com/search",
        reason="DataDome CAPTCHA",
        page=page,
        created_at=now,
        expires_at=now + timedelta(minutes=5),
    )
    manager._challenges[challenge.id] = challenge

    state = await manager.challenge_state(challenge.id)

    assert state["pageTitle"] == "King Jouet (neuf)"
    assert state["pageUrl"] == challenge.source_url


def test_different_interactive_sets_cannot_overlap() -> None:
    manager = InteractivePriceManager()
    now = datetime.now(UTC)
    manager._operations["active"] = InteractiveOperation(
        "active",
        "76924-1",
        "running",
        now,
        now,
    )
    manager._active_by_set["76924-1"] = "active"

    with pytest.raises(RuntimeError, match="déjà en cours"):
        manager.start("10350-1")


@pytest.mark.asyncio
async def test_background_block_records_captcha_without_raising() -> None:
    statuses: list[tuple[str, str]] = []

    async def blocked():
        raise ScrapeBlocked("DataDome CAPTCHA", "https://www.king-jouet.com/search")

    interactive_prices.prices.clear_captcha_requirement("kingJouet")
    try:
        result = await interactive_prices.prices._run_source(
            "kingJouet",
            blocked,
            lambda source, status: statuses.append((source, status)),
            browser_backed=True,
            bypass_cooldown=True,
        )
        assert result is None
        assert ("kingJouet", "captcha_required") in statuses
        assert "kingJouet" in interactive_prices.prices.captcha_required_sources()
    finally:
        interactive_prices.prices.clear_captcha_requirement("kingJouet")


@pytest.mark.asyncio
async def test_restore_loads_only_unexpired_encrypted_cookies() -> None:
    manager = InteractivePriceManager()
    future = datetime.now(UTC).timestamp() + 3600
    expired = datetime.now(UTC).timestamp() - 3600
    stored = json.dumps(
        [
            {"name": "valid", "value": "secret", "domain": ".king-jouet.com", "expires": future},
            {"name": "old", "value": "secret", "domain": ".king-jouet.com", "expires": expired},
        ]
    )

    async def credential(_session, key):
        return stored if str(key).endswith(":kingJouet") else None

    with (
        patch.object(interactive_prices, "get_credential", side_effect=credential),
        patch.object(interactive_prices.browser, "configure_restored_cookies") as configure,
    ):
        await manager.restore(None)

    configure.assert_called_once()
    restored = configure.call_args.args[0]
    assert [cookie["name"] for cookie in restored] == ["valid"]


@pytest.mark.asyncio
async def test_blocked_replay_validates_once_then_retries_every_blocked_set() -> None:
    manager = InteractivePriceManager()
    prices = interactive_prices.prices
    prices._blocked_sets.clear()
    prices._blocked_pages.clear()
    for set_num in ("1-1", "2-1", "3-1"):
        prices._track_blocked("kingJouet", set_num, "captcha_required")
    prices._track_block_page(
        "kingJouet", ScrapeBlocked("DataDome CAPTCHA", "https://www.king-jouet.com/s")
    )
    assert prices.blocked_sources() == {"kingJouet": ["1-1", "2-1", "3-1"]}

    async def validated(operation, _lego_set, source, _blocked):
        operation.resolved_sources.append(source)
        return None

    replayed: list[str] = []

    async def refresh(_session, lego_set, source, **_kwargs):
        replayed.append(lego_set.set_num)
        prices._track_blocked(source, lego_set.set_num, "completed")

    def lego_set(_session, set_num):
        return LegoSet(set_num, "x", 2024, 1, 0, None, None)

    with (
        patch.object(manager, "_lego_set", new=AsyncMock(side_effect=lego_set)),
        patch.object(manager, "_retry_blocked_source", new=AsyncMock(side_effect=validated)),
        patch.object(prices, "refresh_retail_source", new=refresh),
        patch.object(interactive_prices, "session_scope", _session_scope),
        patch.object(interactive_prices.settings, "scrape_delay_between_sets", 0),
    ):
        operation = manager.start_blocked()
        await manager._operations[operation["operationId"]].task

    final = manager.state(operation["operationId"])
    assert final["status"] == "completed"
    assert (final["replayDone"], final["replayTotal"]) == (1 + len(replayed), 3)
    assert replayed == ["2-1", "3-1"]  # "1-1" is replayed inside the (mocked) validation
    assert final["warning"] is None or "encore requis" in final["warning"]


def test_blocked_sets_expire_after_one_day(monkeypatch) -> None:
    prices = interactive_prices.prices
    prices._blocked_sets.clear()
    prices._blocked_pages.clear()
    prices._blocked_pages["kingJouet"] = ("captcha", "https://example.test")
    now = [1_000_000.0]
    monkeypatch.setattr(prices.time, "monotonic", lambda: now[0])

    prices._track_blocked("kingJouet", "1-1", "captcha_required")
    now[0] += prices.BLOCKED_SET_MAX_AGE_SECONDS - 1
    prices._track_blocked("kingJouet", "2-1", "captcha_required")
    assert prices.blocked_sources() == {"kingJouet": ["1-1", "2-1"]}

    now[0] += 1
    assert prices.blocked_sources() == {"kingJouet": ["2-1"]}
    now[0] += prices.BLOCKED_SET_MAX_AGE_SECONDS
    assert prices.blocked_sources() == {}


def test_warnings_accumulate_one_per_line_without_repeating() -> None:
    operation = InteractiveOperation("op", "75192-1", "running", datetime.now(UTC), datetime.now(UTC))
    assert operation.warning is None
    operation.add_warning("King Jouet refuse.")
    operation.add_warning("JouéClub refuse.")
    operation.add_warning("King Jouet refuse.")  # the same refusal is not said twice
    assert operation.warning == "King Jouet refuse.\nJouéClub refuse."


@pytest.mark.asyncio
async def test_two_retailers_refusing_the_session_are_both_reported() -> None:
    """After skipping Cultura, King Jouet then JouéClub both refuse; only the last used to show."""
    manager = InteractivePriceManager()
    lego_set = LegoSet("75192-1", "Millennium Falcon", 2017, 1, 7541, None, None)
    blocked = {
        "kingJouet": "https://www.king-jouet.com/search",
        "joueclub": "https://www.joueclub.fr/recherche",
    }

    async def initial_refresh(_session, _target, **kwargs):
        for source, url in blocked.items():
            kwargs["on_captcha"](source, ScrapeBlocked("DataDome CAPTCHA", url))
        return {}

    async def still_blocked(_operation, _lego_set, source, current):
        return current

    async def refused(_operation, _lego_set, _source, _blocked):
        raise interactive_prices.browser.InteractiveChallengeUnavailable("pas de slider")

    with (
        patch.object(manager, "_lego_set", new=AsyncMock(return_value=lego_set)),
        patch.object(manager, "_retry_blocked_source", new=AsyncMock(side_effect=still_blocked)),
        patch.object(manager, "_resolve_source", new=AsyncMock(side_effect=refused)),
        patch.object(interactive_prices, "session_scope", _session_scope),
        patch.object(interactive_prices.prices, "refresh_set_prices", new=initial_refresh),
    ):
        operation = manager.start("75192-1")
        await manager._operations[operation["operationId"]].task

    warning = manager.state(operation["operationId"])["warning"]
    assert "King Jouet" in warning and "JouéClub" in warning
    assert warning.count("\n") == 1
