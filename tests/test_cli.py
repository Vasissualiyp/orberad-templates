"""The command line, run as its own process over a home with the invented history."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from orberad import groups
from orberad.agents import records
from orberad.hosts import fleet
from orberad.model.types import Actor
from orberad.testing.web import PERSON

from fixtures import make_history

SRC = str(Path(__file__).resolve().parent.parent / "src")


@pytest.fixture
def home(isolated, monkeypatch):
    monkeypatch.setenv("ORBERAD_CONTRIB", "orberad_templates:contributor")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([SRC, os.environ.get("PYTHONPATH", "")]))
    for name in ("demo-project", "docs"):
        groups.apply("new", Actor("cli", human=True), None, name=name)
    make_history.write_ledger(isolated / "state", time.time())
    base = Path(os.environ["HOME"])
    for name in ("src/demo-project", "notes"):
        (base / name).mkdir(parents=True, exist_ok=True)
    return isolated


def orberad(*args, env=None, code=0):
    """`orberad templates ...` as a person types it: the tests themselves may run inside an
    agent."""
    done = subprocess.run(
        [sys.executable, "-P", "-c", PERSON, "templates", *args],
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == code, (done.returncode, done.stdout, done.stderr)
    return done


def listed(*args):
    return json.loads(orberad(*args, "--json").stdout)["templates"]


def first(group="demo-project"):
    return listed("ls", "--group", group)[0]


def test_list_as_text_and_json(home):
    text = orberad().stdout
    assert "▌demo-project (g-demo-project)" in text and "▌docs (g-docs)" in text
    rows = listed("ls", "--group", "demo")
    assert rows and len(rows) <= 8 and {t["group_name"] for t in rows} == {"demo-project"}
    assert "▌" not in orberad("--group", "docs").stdout.replace("▌docs", "")
    assert "no group" in orberad("--group", "nothing", code=4).stderr


def test_changes_round_trip(home):
    a, b = listed("ls", "--group", "demo-project")[:2]
    assert orberad("pin", b["id"]).stdout == "ok\n"
    top = first()
    assert top["id"] == b["id"] and top["pinned"]
    assert "★" in orberad("--group", "demo-project").stdout
    orberad("rename", b["id"][:8], "Tidy up")
    assert first()["name"] == "Tidy up"
    orberad("edit", b["id"], "--prompt", "start here", "--model", "model-z")
    assert (first()["prompt"], first()["model"]) == ("start here", "model-z")
    file = Path(os.environ["HOME"]) / "p.txt"
    file.write_text("from a file\n")
    orberad("edit", b["id"], "--prompt-file", str(file), "--no-model")
    assert first()["prompt"] == "from a file\n" and first()["model"] == b["model"]
    orberad("edit", b["id"], "--no-prompt")
    orberad("rename", b["id"], "--clear")
    assert (first()["prompt"], first()["name"]) == ("", None)
    orberad("pin", a["id"])
    orberad("order", "--group", "demo-project", a["id"], b["id"])
    assert [t["id"] for t in listed("ls", "--group", "demo-project")[:2]] == [a["id"], b["id"]]
    orberad("unpin", a["id"])
    orberad("hide", b["id"])
    assert b["id"] not in [t["id"] for t in listed("ls", "--group", "demo-project")]
    assert b["id"] in [t["id"] for t in listed("ls", "--group", "demo-project", "--all")]
    orberad("unhide", b["id"])
    done = json.loads(orberad("reset", b["id"], "--json").stdout)
    assert done["id"] == b["id"] and done["rev"] > 0
    assert not listed("ls", "--group", "demo-project")[0]["pinned"]


def test_bad_prompt_files_and_ids(home):
    one = first()["id"]
    assert "regular file" in orberad("edit", one, "--prompt-file", "/dev/null", code=2).stderr
    long = Path(os.environ["HOME"]) / "long"
    long.write_text("x" * 4001)
    orberad("edit", one, "--prompt-file", str(long), code=2)
    orberad("edit", one, "--prompt", "password=hunter2hunter2", code=2)
    assert "unknown template" in orberad("hide", "t-ffffffff", code=4).stderr


def test_an_agent_may_list_and_dry_run_but_not_change(home):
    agent = {"ORBERAD_AGENT": "fake-000000000000"}
    one = first()["id"]
    orberad("edit", one, "--prompt", "the person's own words")
    for args in (("hide", one), ("pin", one), ("save", "box1/fake-1"), ("refresh",)):
        assert "may start templates, not change them" in orberad(*args, env=agent, code=3).stderr
    rows = json.loads(orberad("--json", env=agent).stdout)["templates"]
    assert rows and all(t["prompt"] == "" and t["prompt_hint"] is None for t in rows)
    assert "hint:" not in orberad(env=agent).stdout
    dry = orberad("start", one, "--dry-run", env=agent).stdout
    assert "(dry run)" in dry and "person's own words" not in dry
    assert "person's own words" in orberad("start", one, "--dry-run").stdout


def test_dry_run_text_and_blocked(home):
    one = first()["id"]
    text = orberad("start", one, "--dry-run").stdout
    assert f"template {one} (dry run): would start claude on box1:~/src/demo-project" in text
    assert "tmux demo" in text and "group demo-project" in text
    blocked = next(t for t in listed("ls", "--group", "docs") if t["host"] == "box9")
    assert "blocked: template is greyed" in orberad("start", blocked["id"], "--dry-run").stdout
    orberad("start", blocked["id"], code=3)


def test_refresh_counts_rows(home):
    assert orberad("refresh").stdout == "ledger: 0 rows changed\n"


def test_save_and_start_a_real_agent(home, real_tmux_bin):
    """The fake harness in a tmux window of this test's own server."""
    group = "docs"
    one = next(t for t in listed("ls", "--group", group) if t["host"] == "box1")
    orberad("edit", one["id"], "--model", "fake-1", "--no-prompt")
    started = json.loads(orberad("start", one["id"], "--json").stdout)
    assert started["agent"]["ref"].startswith("box1/")
    fleet.forget()
    rec = records.fetch(started["agent"]["ref"])
    assert rec.refs["templates"] == one["id"] and rec.origin == "templates"

    saved = json.loads(
        orberad(
            "save", started["agent"]["ref"], "--group", group, "--name", "Kept", "--json"
        ).stdout
    )
    kept = next(t for t in listed("ls", "--group", group) if t["id"] == saved["id"])
    assert kept["source"] == "saved" and kept["name"] == "Kept"
    assert (kept["kind"], kept["cwd"]) == (rec.kind, "~/notes")
