"""The terminal view: the same words as the page, the same signature, and no way for recorded text to steer the terminal."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from textual.pilot import Pilot
from textual.widgets import Input, OptionList, Static, TabbedContent

from aef import view
from aef.core.governance.keys import Passkey, WrongPassphrase
from aef.demo import PASSPHRASE, fail, write_session
from aef.service import Service
from aef.tui import Ask, Proposal, Review, safe

Step = Callable[[Review, Pilot[None]], Awaitable[None]]


def drive(service: Service, steps: Step, proposal: str | None = None, size: tuple[int, int] = (100, 30)) -> None:
    async def go() -> None:
        app = Review(service, proposal)
        async with app.run_test(size=size) as pilot:
            await settle(app, pilot)
            await steps(app, pilot)

    asyncio.run(go())


async def settle(app: Review, pilot: Pilot[None]) -> None:
    for _ in range(3):
        await pilot.pause()
        await app.workers.wait_for_complete()
    await pilot.pause()


def text(app: Review) -> str:
    return "\n".join(str(s.render()) for s in app.screen.query(Static))


async def press_go(pilot: Pilot[None]) -> None:
    await pilot.pause(0.3)  # A button ignores a second press while it still shows the first.
    await pilot.click("#go")


async def sign(app: Review, pilot: Pilot[None], passphrase: str) -> None:
    app.screen.query_one("#passphrase", Input).value = passphrase
    await pilot.press("enter")
    await settle(app, pilot)


def test_approve_and_revoke_with_the_keyboard(service: Service) -> None:
    first = service.proposals("proposed")[0]["id"]

    async def steps(app: Review, pilot: Pilot[None]) -> None:
        await pilot.press("enter")
        await settle(app, pilot)
        assert isinstance(app.screen, Proposal) and app.screen.proposal == first
        await pilot.press("v")  # Nothing to revoke yet.
        assert isinstance(app.screen, Proposal)
        await pilot.press("a")
        await settle(app, pilot)
        await sign(app, pilot, "not the passphrase")
        assert isinstance(app.screen, Ask) and "does not open" in text(app)
        assert service.proposals("approved") == []
        await sign(app, pilot, PASSPHRASE)
        assert isinstance(app.screen, Proposal) and "Approved" in text(app)
        assert [p["id"] for p in service.proposals("approved")] == [first]
        await pilot.press("v")
        await settle(app, pilot)
        await sign(app, pilot, PASSPHRASE)
        assert service.proposal(first)["status"] == "revoked"

    drive(service, steps)
    assert service.verify() == []


def test_escape_signs_nothing(service: Service) -> None:
    async def steps(app: Review, pilot: Pilot[None]) -> None:
        await pilot.press("a")
        await settle(app, pilot)
        app.screen.query_one("#passphrase", Input).value = PASSPHRASE
        await pilot.press("escape")
        assert isinstance(app.screen, Proposal)

    drive(service, steps, service.proposals("proposed")[0]["id"])
    assert service.proposals("approved") == []


def test_only_the_text_that_was_shown_is_signed(service: Service, monkeypatch: pytest.MonkeyPatch) -> None:
    first = service.proposals("proposed")[0]["id"]
    real = service.proposal
    monkeypatch.setattr(service, "proposal", lambda pid: real(pid) | {"content_hash": "0" * 64})

    async def steps(app: Review, pilot: Pilot[None]) -> None:
        await pilot.press("a")
        await settle(app, pilot)
        await sign(app, pilot, PASSPHRASE)
        assert isinstance(app.screen, Ask)

    drive(service, steps, first)
    assert service.proposals("approved") == []


@pytest.mark.parametrize("size", [(60, 20), (160, 45)])
def test_every_fact_and_all_proof_is_there(service: Service, size: tuple[int, int]) -> None:
    first = service.proposals("proposed")[0]["id"]
    card = view.card(service.proposal(first))

    async def steps(app: Review, pilot: Pilot[None]) -> None:
        seen = text(app)
        for name, value in card["facts"]:
            assert name in seen and safe(value) in seen
        for part in card["proof"]:
            for _, line in part.get("texts", []):
                assert safe(line).rstrip("\n") in seen
        sheet = app.screen.query_one("#sheet")
        assert sheet.max_scroll_x == 0

    drive(service, steps, first, size)


def test_recorded_text_cannot_steer_the_terminal(service: Service, monkeypatch: pytest.MonkeyPatch) -> None:
    evil = "[red]x[/red] [@click=app.quit]y[/] \x1b]52;c;aGk=\x07\x1b[2J\u202eabc\u200b\x9b1m\rhidden"
    real = service.proposal
    monkeypatch.setattr(service, "proposal", lambda pid: real(pid) | {"title": evil, "solution": evil})

    async def steps(app: Review, pilot: Pilot[None]) -> None:
        seen = text(app)
        assert "[red]x[/red] [@click=app.quit]y[/] <U+001B>]52" in seen and "<U+202E>abc<U+200B><U+009B>1m<U+000D>hidden" in seen
        assert not set(seen) & set("\x1b\x07\x9b\r\u202e\u200b")

    drive(service, steps, service.proposals("proposed")[0]["id"])


def test_all_sections_open_and_match_the_page(service: Service) -> None:
    seen = view.overview(service.overview())

    async def steps(app: Review, pilot: Pilot[None]) -> None:
        for n in range(1, 8):
            await pilot.press(str(n))
            await pilot.pause()
        shown = text(app)
        for part in (*seen["headline"], seen["subline"], seen["integrity"], seen["activity"][0][0]):
            assert part in shown
        assert app.screen.query_one("#problems-list", OptionList).option_count == len(seen["rows"])
        await pilot.press("3", "enter")
        await settle(app, pilot)
        assert isinstance(app.screen, Proposal) and app.screen.proposal == seen["rows"][0]["proposal"]

    drive(service, steps)


def test_the_key_is_made_and_changed_here(make: Any) -> None:
    service = make(key=False)

    async def steps(app: Review, pilot: Pilot[None]) -> None:
        await pilot.press("8")
        await pilot.click("#make")
        await settle(app, pilot)
        for fresh, again, problem in (("short", "short", "10 characters"), ("long enough 1", "long enough 2", "do not match")):
            app.screen.query_one("#fresh", Input).value, app.screen.query_one("#again", Input).value = fresh, again
            await press_go(pilot)
            await settle(app, pilot)
            assert problem in text(app) and not service.key.exists
        app.screen.query_one("#again", Input).value = "long enough 1"
        await press_go(pilot)
        await settle(app, pilot)
        service.key.unlock("long enough 1")
        await pilot.click("#change")
        await settle(app, pilot)
        for name, value in (("passphrase", "long enough 1"), ("fresh", "a newer one 2"), ("again", "a newer one 2")):
            app.screen.query_one(f"#{name}", Input).value = value
        await press_go(pilot)
        await settle(app, pilot)

    drive(service, steps)
    service.key.unlock("a newer one 2")
    with pytest.raises(WrongPassphrase):
        service.key.unlock("long enough 1")


def test_a_passkey_can_be_removed_here(service: Service) -> None:
    service.add_passkey(PASSPHRASE, Passkey("touch-id", "ab" * 32), "cd" * 32)

    async def steps(app: Review, pilot: Pilot[None]) -> None:
        await pilot.press("8")
        app.screen.query_one("#passkeys").focus()
        await pilot.press("enter")
        await settle(app, pilot)
        await sign(app, pilot, PASSPHRASE)

    drive(service, steps)
    assert service.key.passkeys() == []


def test_an_altered_record_is_said_loudly(service: Service, monkeypatch: pytest.MonkeyPatch) -> None:
    real = service.overview
    monkeypatch.setattr(service, "overview", lambda: real() | {"integrity": ["Decision 1 was changed"]})

    async def steps(app: Review, _: Pilot[None]) -> None:
        assert app.screen.query_one("#alarm").display and "Decision 1 was changed" in text(app)

    drive(service, steps)


def test_without_a_terminal_it_says_what_to_do(service: Service) -> None:
    done = subprocess.run([sys.executable, "-m", "aef", "tui"], env={**os.environ, "AEF_HOME": str(service.home)}, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=30)
    assert done.returncode == 1 and "ssh -t" in done.stderr


def test_what_only_the_owner_can_fix_has_its_own_tab(make: Any) -> None:
    def sessions(folder: Path) -> None:
        for n in (1, 2):
            write_session(folder, f"s{n}", "Open the pull request", [fail("gh pr create", "gh: authentication failed", 4)], n)

    async def steps(app: Review, pilot: Pilot[None]) -> None:
        await pilot.press("4")
        await pilot.pause()
        tabs = app.screen.query_one("#tabs", TabbedContent)
        assert tabs.active == "yours" and str(tabs.get_tab("yours").label) == "Yours (1)"
        seen = str(app.screen.query_one("#yours-text", Static).render())
        assert "Still happening" in seen and "What you can do: Check which login" in seen and "authentication failed" in seen
        assert app.screen.query_one("#problems-list", OptionList).option_count == 0

    drive(make(sessions=sessions), steps)
