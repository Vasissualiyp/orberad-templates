"""The Templates page in a browser, over a server with fixture data."""

import json
import os
import re
import time
from pathlib import Path

import pytest
from agentctl_core.agents import records
from agentctl_core.kernel.clock import FakeClock
from agentctl_core.kernel.store import JsonStore
from agentctl_core.model.types import Agent
from agentctl_core.testing.browser import (
    DESKTOP,
    PHONE,
    assert_clean,
    browser_page,
    paired_page,
    watch_console,
)
from playwright.sync_api import expect

from actl_templates.ledger import Ledger
from fixtures import make_history

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("browsers")]
MARKUP = '<img src=x onerror="window.__ran=1"><b>bold</b>'


def open_templates(server, page, group="g-demo-project"):
    paired_page(server, page)
    page.goto(f"{server.url}app/x/templates/{group}")
    page.locator(".tp-row").first.wait_for()


def rows(page):
    return page.locator(".tp-row")


def with_alternative(home):
    """The invented history has no second model used often enough: recent agents with opus, in the
    ledger that the server reads, make sonnet the alternative."""
    now = time.time()
    path = home / "state" / "plugins" / "templates" / "ledger.json"
    Ledger(JsonStore(path), FakeClock(now)).merge(make_history.alternative_rows(now))


def menu(page, row, item):
    row.get_by_role("button", name="More").click()
    page.get_by_role("menuitem", name=item).click()


def test_list_change_and_start(server):
    with browser_page() as page:
        watch = watch_console(page)
        open_templates(server, page)
        expect(page.get_by_role("button", name="demo-project", pressed=True)).to_be_visible()
        expect(page.locator(".tp-note").first).to_contain_text("from box1")
        expect(rows(page).first).to_contain_text(re.compile(r"\d+ agents, last .* ago"))
        greyed = page.locator(".tp-row.tp-stale").first
        expect(greyed).to_contain_text("unknown machine")
        expect(greyed.get_by_role("button", name="Start")).to_be_disabled()

        second = rows(page).nth(1)
        key = second.get_attribute("data-id")
        menu(page, second, "Pin")
        first = rows(page).first
        expect(first).to_have_attribute("data-id", key)
        expect(first.locator(".tp-mark")).to_have_text("★")

        menu(page, first, "Rename…")
        page.get_by_role("textbox", name="Name").fill("Fix the tests")
        page.get_by_role("button", name="Rename").click()
        expect(rows(page).first.locator("strong")).to_have_text("Fix the tests")
        # a named one still says what it is
        expect(rows(page).first.locator(".tp-meta")).to_contain_text("box1 · src/demo-project")

        third = rows(page).nth(1)
        hidden = third.get_attribute("data-id")
        menu(page, third, "Hide")
        expect(page.locator(f'.tp-row[data-id="{hidden}"]')).to_have_count(0)
        page.get_by_label("Show hidden and rare").check()
        expect(page.locator(f'.tp-row[data-id="{hidden}"]')).to_contain_text("hidden")
        page.get_by_label("Show hidden and rare").uncheck()

        page.get_by_role("button", name="docs").click()
        expect(page).to_have_url(re.compile("templates/g-docs"))
        expect(rows(page).first).to_contain_text("notes")
        assert_clean(watch)


def test_start_sheet(server, isolated):
    with browser_page() as page:
        watch = watch_console(page)
        with_alternative(isolated)
        open_templates(server, page)
        row = page.locator(".tp-row", has_text="tmux demo").first
        row.get_by_role("button", name="Start").click()
        sheet = page.locator("dialog.sheet")
        expect(sheet.locator(".tp-facts")).to_contain_text("demo")
        expect(sheet.get_by_role("button", name="Start", exact=True)).to_be_focused()
        expect(sheet.get_by_label("Model")).to_have_value("opus")
        sheet.get_by_role("button", name="sonnet").click()
        expect(sheet.get_by_label("Model")).to_have_value("sonnet")
        hint = sheet.locator(".tp-hint-chip")
        hint.click()
        expect(sheet.get_by_label("First prompt")).to_have_value(re.compile("fix the failing"))
        # a model that the list does not have is said before anything starts
        sheet.get_by_label("Model").fill("made-up-model")
        expect(sheet.locator(".tp-note")).to_contain_text("is passed on as is")
        sheet.get_by_label("Model").fill("")
        sheet.get_by_role("button", name="Start", exact=True).click()
        toast = page.locator(".toast", has_text="Started")
        expect(toast).to_be_visible()
        toast.get_by_role("button", name="Open").click()
        expect(page).to_have_url(re.compile("/app/agents/box1"))
        assert_clean(watch)


def test_a_group_without_templates_offers_a_new_agent(server):
    with browser_page() as page:
        watch = watch_console(page)
        open_templates(server, page, "g-docs")
        while rows(page).count():
            before = rows(page).count()
            menu(page, rows(page).first, "Hide")
            expect(rows(page)).to_have_count(before - 1)
        expect(page.locator(".tp-empty")).to_contain_text("No templates yet")
        page.locator(".tp-empty").get_by_role("button", name="New agent").click()
        expect(page).to_have_url(re.compile(r"/app/new\?group=g-docs"))
        assert_clean(watch)


def test_a_chip_of_the_new_form_fills_it_and_starts_nothing(server):
    with browser_page() as page:
        watch = watch_console(page)
        open_templates(server, page)
        label = rows(page).first.locator("strong").inner_text()
        page.goto(f"{server.url}app/new?group=g-demo-project")
        chips = page.get_by_role("group", name="Common in this group")
        chips.get_by_role("button", name=label).first.click()
        expect(page.locator(".new-sources [role=status]")).to_contain_text(label)
        expect(page).to_have_url(re.compile("/app/new"))
        assert_clean(watch)


def test_keys(server):
    with browser_page() as page:
        watch = watch_console(page)
        open_templates(server, page)
        page.keyboard.press("j")
        expect(rows(page).first).to_be_focused()
        page.keyboard.press("j")
        expect(rows(page).nth(1)).to_be_focused()
        page.keyboard.press("k")
        page.keyboard.press("Enter")
        sheet = page.locator("dialog.sheet")
        expect(sheet).to_be_visible()
        page.keyboard.press("Escape")
        expect(sheet).to_have_count(0)
        page.keyboard.press("1")
        expect(sheet).to_be_visible()
        assert_clean(watch)


def test_text_of_a_template_is_never_markup(server):
    with browser_page() as page:
        watch = watch_console(page)
        open_templates(server, page)
        first = rows(page).first
        menu(page, first, "Edit prompt and model…")
        page.get_by_label("First prompt").fill(MARKUP)
        page.get_by_role("button", name="Save").click()
        menu(page, rows(page).first, "Rename…")
        page.get_by_role("textbox", name="Name").fill(MARKUP[:60])
        page.get_by_role("button", name="Rename").click()
        expect(rows(page).first.locator("strong")).to_have_text(MARKUP[:60])
        rows(page).first.get_by_role("button", name="Start").click()
        expect(page.get_by_label("First prompt")).to_have_value(MARKUP)
        expect(page.locator(".tp img, dialog.sheet img, dialog.sheet b")).to_have_count(0)
        assert page.evaluate("window.__ran") is None
        assert_clean(watch)


def test_save_an_agent_as_a_template(server):
    with browser_page() as page:
        watch = watch_console(page)
        open_templates(server, page, "g-docs")
        before = rows(page).count()
        cards = page.evaluate("fetch('/api/fleet').then((r) => r.json())")["cards"]
        card = next(c for c in cards if c["host"] == "box1" and not c.get("parent"))
        # the fixture's agents have no records: give one of them a record to save
        home = Path(os.environ["HOME"])
        records.context().store.create(
            Agent(
                key=card["ref"].partition("/")[2],
                host="box1",
                kind=card["kind"],
                cwd=str(home / "notes"),
                state="done",
                model="model-kept",
                started_at="2026-01-01T00:00:00Z",
                last_event_at="2026-01-01T00:00:00Z",
            )
        )
        sent = {}
        page.route(
            "**/api/x/templates/save",
            lambda route: (
                sent.update(json.loads(route.request.post_data)),
                route.continue_(post_data=json.dumps({**sent, "group": "g-docs"})),
            ),
        )
        page.goto(f"{server.url}app/agents")
        row = page.locator(f'[data-card][data-ref="{card["ref"]}"]').first
        row.wait_for()
        row.click(button="right")
        page.get_by_role("menuitem", name="Save as template").click()
        expect(page.locator(".toast", has_text="Saved as template")).to_be_visible()
        assert sent["ref"] == card["ref"] and sent["via"] == "click"
        page.goto(f"{server.url}app/x/templates/g-docs")
        expect(page.locator(".tp-row", has_text="model-kept")).to_contain_text("+")
        assert rows(page).count() == before + 1
        assert_clean(watch)


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize(("size", "viewport"), [("desktop", DESKTOP), ("phone", PHONE)])
def test_pictures(server, tmp_path, scheme, size, viewport):
    shots = Path(os.environ.get("ACTL_SHOTS") or tmp_path)
    shots.mkdir(parents=True, exist_ok=True)
    with browser_page(viewport=viewport, color_scheme=scheme) as page:
        watch = watch_console(page)
        open_templates(server, page)
        menu(page, rows(page).nth(1), "Pin")
        expect(rows(page).first.locator(".tp-mark")).to_be_visible()
        page.screenshot(path=shots / f"templates-{size}-{scheme}.png")
        rows(page).first.get_by_role("button", name="Start").click()
        expect(page.locator("dialog.sheet .tp-facts")).to_be_visible()
        page.wait_for_timeout(700)  # the look at what would start
        page.screenshot(path=shots / f"templates-{size}-{scheme}-sheet.png")
        assert_clean(watch)
