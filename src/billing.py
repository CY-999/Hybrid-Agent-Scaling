"""Atomic peak-price reservations, provider receipts, and exact-prefix replay."""

import hashlib
import json
import sqlite3
import time
import urllib.request
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from settings import ROOT, OUT, PACKAGE
import os, ssl
from datetime import datetime
from zoneinfo import ZoneInfo
from decimal import Decimal as D


def append(path, data):
    with path.open("a") as f:
        f.write(json.dumps(data, ensure_ascii=False) + "\n")
        f.flush()


def credentials():
    cfg = {}
    for line in (PACKAGE / ".env").read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip().strip("\"'")
    if (
        cfg.get("OPENAI_BASE_URL", "").rstrip("/")
        not in ("https://api.deepseek.com", "https://api.deepseek.com/v1")
        or cfg.get("TASK_MODEL") != "deepseek-flash"
        or not cfg.get("OPENAI_API_KEY")
    ):
        raise ValueError(
            "Missing configuration or unverified endpoint/model; no paid calls permitted"
        )
    return cfg


class ToolAPI:
    def __init__(self, folder, task):
        self.directory = folder
        self.cfg = credentials()
        context = ssl.create_default_context()

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        self.opener = urllib.request.build_opener(
            NoRedirect(), urllib.request.HTTPSHandler(context=context)
        )


def fee(raw):
    u = raw["usage"]
    t = datetime.fromtimestamp(raw["created"], ZoneInfo("Asia/Shanghai"))
    peak = t.weekday() < 5 and (9 <= t.hour < 12 or 14 <= t.hour < 18)
    assert (
        u["prompt_cache_hit_tokens"] + u["prompt_cache_miss_tokens"]
        == u["prompt_tokens"]
    )
    assert u["prompt_tokens"] + u["completion_tokens"] == u["total_tokens"]
    return (
        (
            D(".02") * u["prompt_cache_hit_tokens"]
            + u["prompt_cache_miss_tokens"]
            + 4 * u["completion_tokens"]
        )
        * (2 if peak else 1)
        / 1000000
    )


CAP = min(Decimal("15.79041410"), Decimal(os.environ.get("HYBRID_CAP_CNY", "0")))
UNIT = 100_000_000
DB = OUT / "billing.sqlite"


def connect():
    return sqlite3.connect(DB, timeout=60)


def setup():
    OUT.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db:
        db.execute("pragma journal_mode=WAL")
        db.execute(
            "create table if not exists requests (id text primary key, reserve integer, paid integer, tokens integer, reasoning integer)"
        )
        db.commit()


def spent():
    with closing(connect()) as db:
        total = db.execute(
            "select coalesce(sum(coalesce(paid,reserve)),0) from requests"
        ).fetchone()[0]
    return Decimal(total) / UNIT


class Limit(Exception):
    pass


def reserve(key, amount):
    while True:
        with closing(connect()) as db:
            db.execute("begin immediate")
            actual, allocated = db.execute(
                "select coalesce(sum(paid),0),coalesce(sum(coalesce(paid,reserve)),0) from requests"
            ).fetchone()
            if actual + amount > int(CAP * UNIT):
                raise Limit("Peak-price request would exceed stage cap")
            if allocated + amount <= int(CAP * UNIT):
                db.execute(
                    "insert into requests(id,reserve) values (?,?)", (key, amount)
                )
                db.commit()
                return
        time.sleep(0.4)


class API(ToolAPI):
    def __init__(self, folder, task, thinking=False):
        super().__init__(folder, task)
        self.thinking = thinking
        self.cached = []
        for archive in sorted(folder.glob("archive-*.jsonl")):
            requests = {}
            for line in archive.open():
                event = json.loads(line)
                if event["event"] == "request":
                    requests[event["id"]] = event
                elif event["event"] == "response":
                    self.cached.append(
                        (requests[event["id"]]["body"], event["response"])
                    )
        self.index = 0

    def ask(self, hist, tools=None, temperature=0.8):
        limit = 3072 if self.thinking else 2048
        body = dict(
            model="deepseek-flash",
            messages=hist,
            thinking={"type": "enabled" if self.thinking else "disabled"},
            max_tokens=limit,
            stream=False,
        )
        if not self.thinking:
            body["temperature"] = temperature
        if tools:
            body["tools"] = tools
        if self.index < len(self.cached):
            original, raw = self.cached[self.index]
            if original == body:
                self.index += 1
                return raw["choices"][0]["message"]
            self.index = len(self.cached)
        bound = (
            Decimal(
                2 * (len(json.dumps(body, ensure_ascii=False).encode()) + 8192)
                + 8 * limit
            )
            / 1000000
        )
        key = f"{self.directory.relative_to(OUT)}/{time.time_ns()}"
        reserve(key, int(bound * UNIT))
        log = self.directory / "api.jsonl"
        append(log, dict(event="request", id=key, body=body))
        req = urllib.request.Request(
            self.cfg["OPENAI_BASE_URL"].rstrip("/") + "/chat/completions",
            data=json.dumps(body).encode(),
            headers={
                "Authorization": "Bearer " + self.cfg["OPENAI_API_KEY"],
                "Content-Type": "application/json",
            },
        )
        with self.opener.open(req, timeout=150) as response:
            raw = json.load(response)
        append(log, dict(event="response", id=key, response=raw))
        charge = fee(raw)
        assert raw["model"] == body["model"] and charge <= bound
        usage = raw["usage"]
        with closing(connect()) as db:
            db.execute(
                "update requests set paid=?, tokens=?, reasoning=? where id=?",
                (
                    int(charge * UNIT),
                    usage["total_tokens"],
                    usage.get("completion_tokens_details", {}).get(
                        "reasoning_tokens", 0
                    ),
                    key,
                ),
            )
            db.commit()
        return raw["choices"][0]["message"]
