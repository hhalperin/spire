"""Opt-in project play. Run with --path DIR and a JSON request, or use MCP.

The host supplies SPIRE_PROJECT_STATE (an absolute SQLite filename outside the
workspace). Only the evaluator can supply a verdict. Never read deck.json here.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "tools" / "project" / "verify.mjs"
CAMPAIGN = ROOT / "content" / "csv-project.json"
MAX_BYTES = 512 * 1024


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def snapshot(repo):
    """Only index.html is delivered. The verifier never loads workspace dependencies."""
    # Fail closed where we cannot open the workspace and artifact without
    # following links. The host owns the workspace's parent directory.
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        raise Refused("unsupported_host", "Project checks require POSIX no-follow opens.")
    try:
        directory = os.open(repo, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        try:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            try:
                fd = os.open("index.html", flags, dir_fd=directory)
            except FileNotFoundError:
                return "empty", ""
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise Refused("invalid_artifact", "Use a single-link regular file.")
                with os.fdopen(fd, "rb", closefd=False) as stream:
                    data = stream.read(MAX_BYTES + 1)
            finally:
                os.close(fd)
        finally:
            os.close(directory)
        if len(data) > MAX_BYTES:
            raise Refused("invalid_artifact", "Keep index.html within 512 KiB.")
        return hashlib.sha256(data).hexdigest(), data.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise Refused("invalid_artifact", "Use a readable regular UTF-8 index.html.") from exc


def verify(card, html):
    """Drive the pinned browser harness, then independently parse exported bytes."""
    import subprocess

    if not html.strip():
        return False, "Create index.html in the project directory first."
    token = secrets.token_hex(6)
    rows = [["Name", "Notes", "Extra"], [token, 'He said "yes", twice', ""],
            ["Zoë", "two\nlines", "42"]]
    edited = f'New "{token}", value\nnext line'
    source = io.StringIO(newline="")
    csv.writer(source).writerows(rows)
    request = dict(card=card, html=html, csv=source.getvalue(), rows=rows, edited=edited)
    try:
        result = subprocess.run(
            ["node", str(CHECKER)], cwd=ROOT, input=json.dumps(request).encode(),
            env={key: os.environ[key] for key in (
                "PATH", "HOME", "SPIRE_CHROMIUM", "PLAYWRIGHT_BROWSERS_PATH",
                "XDG_CACHE_HOME", "TMPDIR",
            ) if key in os.environ},
            capture_output=True, timeout=35, check=True,
        )
        report = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise Refused("evaluator_unavailable", "Check Node, Playwright and Chromium.") from exc
    if report.get("passed") is not True:
        return False, report["check"]
    if card in ("export", "boss"):
        rows[1][1] = edited
        try:
            parsed = list(csv.reader(io.StringIO(report["output"], newline=""), strict=True))
        except csv.Error:
            parsed = None
        if parsed != rows:
            return False, "Downloaded CSV failed the independent round-trip check."
    return True, report["check"]


def observe(db, campaign, revision):
    receipts = db.execute(
        "SELECT card, id FROM attempts WHERE revision=? AND passed=1 ORDER BY seq",
        (revision,),
    )
    earned = dict(receipts)
    used = db.execute("SELECT count(*) FROM attempts").fetchone()[0]
    left = campaign["attempts"] - used
    hand = [card for card in campaign["cards"] if card["id"] not in earned
            and all(parent in earned for parent in card["requires"])]
    status = "won" if "boss" in earned else "exhausted" if not left else "playing"
    return dict(goal=campaign["goal"], contract=campaign["contract"], status=status,
                revision=revision, turn=used, remaining=left, receipts=earned,
                legal=hand if status == "playing" else [])


def play(db, repo, campaign, args, evaluator):
    revision, html = snapshot(repo)
    state = observe(db, campaign, revision)
    if args == {"action": "observe"}:
        return {"ok": True, "state": state}
    required = {"action", "card", "id", "revision", "turn"}
    if (set(args) != required or args["action"] != "play" or type(args["turn"]) is not int
            or not all(isinstance(args[k], str) for k in ("id", "card", "revision"))
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", args["id"])):
        raise Refused("bad_action", "Use observe, or play with card, id, revision and turn.")
    previous = db.execute("SELECT request, receipt FROM attempts WHERE id=?", (args["id"],))
    prior = previous.fetchone()
    if prior:
        if json.loads(prior[0]) != args:
            raise Refused("id_conflict", "Reuse an ID only for an identical retry.")
        return dict(ok=True, replayed=True, receipt=json.loads(prior[1]), state=state)
    if args["turn"] != state["turn"] or args["revision"] != revision:
        raise Refused("stale", "Observe again after an edit or another action.")
    if args["card"] not in {card["id"] for card in state["legal"]}:
        raise Refused("illegal_card", "Choose an available card from the current observation.")

    passed, detail = evaluator(args["card"], html)
    receipt = dict(id=args["id"], card=args["card"], revision=revision,
                   passed=passed is True, detail=detail, turn=state["turn"] + 1)
    db.execute("INSERT INTO attempts(id, card, revision, passed, request, receipt) "
               "VALUES (?, ?, ?, ?, ?, ?)", (args["id"], args["card"], revision,
                                              receipt["passed"], json.dumps(args),
                                              json.dumps(receipt)))
    # The same edit can race a slow browser check. Charge the attempt, but
    # never use its result to certify different bytes.
    try:
        current, _ = snapshot(repo)
    except Refused as exc:
        # Commit the receipt even when the next observation is impossible.
        return {"ok": False, "receipt": receipt,
                "error": {"code": exc.code, "message": str(exc)}}
    return dict(ok=True, receipt=receipt, state=observe(db, campaign, current))


def dispatch(repo, args, evaluator=verify):
    try:
        repo = Path(repo)
        if repo.is_symlink():
            raise Refused("bad_state", "Use a host-owned workspace directory.")
        repo = repo.resolve(strict=True)
        ledger = Path(os.environ.get("SPIRE_PROJECT_STATE", ""))
        if (not repo.is_dir() or ROOT.is_relative_to(repo) or not ledger.is_absolute()
                or ledger.is_symlink() or ledger.resolve().is_relative_to(repo)
                or (ledger.exists() and (not ledger.is_file() or ledger.stat().st_nlink != 1))):
            raise Refused("bad_state", "Keep evaluator and private ledger outside the project.")
        if not isinstance(args, dict):
            raise Refused("bad_action", "Expected one action object.")
        campaign = json.loads(CAMPAIGN.read_bytes())
        identity = json.dumps([str(repo), *[hashlib.sha256(path.read_bytes()).hexdigest()
                                          for path in (CAMPAIGN, CHECKER, Path(__file__))]])
        db = sqlite3.connect(ledger, timeout=5)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS binding(identity TEXT PRIMARY KEY)")
                db.execute("CREATE TABLE IF NOT EXISTS attempts(seq INTEGER PRIMARY KEY, "
                           "id TEXT UNIQUE, card TEXT, revision TEXT, passed INTEGER, "
                           "request TEXT, receipt TEXT)")
                binding = db.execute("SELECT identity FROM binding").fetchone()
                if not binding:
                    db.execute("INSERT INTO binding VALUES (?)", (identity,))
                elif binding[0] != identity:
                    raise Refused("wrong_run", "Project or rules changed. Use a new ledger.")
                return play(db, repo, campaign, args, evaluator)
        finally:
            db.close()
    except Refused as exc:
        return {"ok": False, "error": {"code": exc.code, "message": str(exc)}}
    except (OSError, ValueError, sqlite3.Error, RuntimeError):
        return {"ok": False, "error": {"code": "project_error",
                                        "message": "Check the host paths and ledger."}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", required=True)
    parser.add_argument("request")
    options = parser.parse_args()
    try:
        request = json.loads(options.request)
    except ValueError:
        request = None
    json.dump(dispatch(options.path, request), sys.stdout)
