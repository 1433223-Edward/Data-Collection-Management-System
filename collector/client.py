"""Read authorized JSON Lines business logs and deliver a durable outbox using the stdlib."""

import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
import urllib.error
import urllib.request
import uuid

TZ = timezone(timedelta(hours=8))
FIELDS = set(
    "event_id event_type project_id site_id device_id session_id user_id task_id timestamp component_id error_code".split()
)
DETAILS = set("blocking duration_seconds pending_bytes upload_id pressure".split())
TYPES = set(
    """CLIENT_STARTED USER_LOGIN TASK_SELECTED RECORD_PAGE_ENTERED RECORD_STARTED RECORD_STOPPED SAVE_COMPLETED
 UPLOAD_STARTED UPLOAD_COMPLETED UPLOAD_FAILED UPLOAD_RETRY DEVICE_ERROR DEVICE_RECOVERED GLOVE_CONNECTED GLOVE_DISCONNECTED
 CALIBRATION_COMPLETED SHIFT_HANDOVER USER_LOGOUT HEARTBEAT BREAK_STARTED BREAK_ENDED PRESSURE_WARNING""".split()
)


def parse(raw, config):
    """Allow-list scalar fields only. Never send full log lines or stack traces."""
    obj = json.loads(raw)
    mapping = config.get("fields", {})
    event = {k: obj[mapping.get(k, k)] for k in FIELDS if mapping.get(k, k) in obj}
    event["event_type"] = config.get("aliases", {}).get(
        event.get("event_type"), event.get("event_type")
    )
    if event["event_type"] not in TYPES:
        return None
    for k in ("device_id", "site_id", "project_id"):
        if k in config:
            event[k] = config[k]
    event.setdefault(
        "event_id", hashlib.sha256(str(event["device_id"]).encode() + raw).hexdigest()
    )
    datetime.fromisoformat(event["timestamp"])
    if not event["session_id"]:
        raise ValueError("session_id required")
    data = obj.get("metadata", {})
    event["metadata"] = {k: v for k, v in data.items() if k in DETAILS}
    if any(
        isinstance(x, (list, dict)) or len(str(x)) > 128
        for x in [
            *(v for k, v in event.items() if k != "metadata"),
            *event["metadata"].values(),
        ]
    ):
        raise ValueError("field too long or not scalar")
    return event


class Outbox:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
          PRAGMA journal_mode=WAL;
          CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY,payload TEXT,blocked INTEGER DEFAULT 0);
          CREATE TABLE IF NOT EXISTS cursors(path TEXT PRIMARY KEY,inode TEXT,offset INTEGER);""")

    def enqueue(self, event):
        self.db.execute(
            "INSERT OR IGNORE INTO outbox(id,payload) VALUES (?,?)",
            (event["event_id"], json.dumps(event)),
        )

    def append(self, events):
        with self.db:
            for item in events:
                self.enqueue(item)

    def read(self, path, config):
        """Commit the cursor in the same transaction as the cached events."""
        info = path.stat()
        key = str(path.absolute())
        previous = self.db.execute(
            "SELECT inode,offset FROM cursors WHERE path=?", (key,)
        ).fetchone()
        offset = (
            previous[1]
            if previous
            and str(info.st_ino) == previous[0]
            and previous[1] <= info.st_size
            else 0
        )
        with path.open("rb") as src, self.db:
            src.seek(offset)
            for _ in range(200):
                line = src.readline(65537)
                if not line:
                    break
                if len(line) > 65536:
                    logging.warning("Overlength row at offset %d", offset)
                    while line and not line.endswith(b"\n"):
                        line = src.readline(65537)
                    offset = src.tell()
                    continue
                if not line.endswith(b"\n"):
                    break
                try:
                    e = parse(line, config)
                    if e:
                        self.enqueue(e)
                except (KeyError, ValueError, AttributeError, TypeError):
                    logging.warning("Invalid row at offset %d", offset)
                offset = src.tell()
            self.db.execute(
                "INSERT OR REPLACE INTO cursors VALUES (?,?,?)",
                (key, str(info.st_ino), offset),
            )

    async def flush(self, send):
        batch = self.db.execute(
            "SELECT id,payload FROM outbox WHERE blocked=0 ORDER BY rowid LIMIT 100"
        ).fetchall()
        if not batch:
            return 0

        async def transmit(items):
            try:
                await asyncio.to_thread(
                    send, [json.loads(payload) for _, payload in items]
                )
            except urllib.error.HTTPError as err:
                if err.code not in (400, 409, 422):
                    raise
                if len(items) > 1:
                    h = len(items) // 2
                    return await transmit(items[:h]) + await transmit(items[h:])
                logging.error("Invalid event quarantined: %s", items[0][0])
                with self.db:
                    self.db.execute(
                        "UPDATE outbox SET blocked=1 WHERE id=?", (items[0][0],)
                    )
                return 0
            with self.db:
                self.db.executemany(
                    "DELETE FROM outbox WHERE id=?", [(eid,) for eid, _ in items]
                )
            return len(items)

        return await transmit(batch)


class Transport:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.token = os.getenv("DCMS_TOKEN", "")

    def post(self, path, data):
        headers = {
            "Content-Type": "application/json",
            "Authorization": "Bearer " + self.token,
        }
        req = urllib.request.Request(
            self.base + path, json.dumps(data).encode(), headers
        )
        with urllib.request.urlopen(req, timeout=8) as response:
            return json.load(response)

    def __call__(self, events):
        if not self.token:
            self.token = self.post(
                "/auth/login",
                dict(
                    username=os.getenv("COLLECTOR_USER", "collector"),
                    password=os.environ["COLLECTOR_PASSWORD"],
                ),
            )["token"]
        try:
            ack = self.post("/events", events)
            if ack["inserted"] + ack["duplicates"] != len(events):
                raise OSError("Missing delivery acknowledgment")
        except urllib.error.HTTPError as err:
            if err.code == 401 and os.getenv("COLLECTOR_PASSWORD"):
                self.token = ""
            raise


def sample(device, kind, session, config, **details):
    return dict(
        event_id=uuid.uuid4().hex,
        event_type=kind,
        project_id=config.get("project_id", 1),
        site_id=config.get("site_id", 1),
        device_id=device,
        session_id=session,
        timestamp=datetime.now(TZ).isoformat(),
        metadata=details,
    )


async def run(args):
    box = Outbox(args.cache)
    config = json.loads(args.config.read_text(encoding="utf-8")) if args.config else {}
    if args.log and not all(
        config.get(k) for k in ("site_id", "project_id", "device_id")
    ):
        raise ValueError(
            "Configure project_id, site_id and device_id before reading logs."
        )
    if not os.getenv("DCMS_TOKEN") and not os.getenv("COLLECTOR_PASSWORD"):
        raise ValueError("Set DCMS_TOKEN or COLLECTOR_PASSWORD.")
    if args.retry_blocked:
        with box.db:
            box.db.execute("UPDATE outbox SET blocked=0")
    send = Transport(args.api)

    async def produce():
        stages = "CLIENT_STARTED USER_LOGIN TASK_SELECTED RECORD_PAGE_ENTERED GLOVE_CONNECTED CALIBRATION_COMPLETED RECORD_STARTED RECORD_STOPPED SAVE_COMPLETED UPLOAD_STARTED UPLOAD_FAILED UPLOAD_RETRY UPLOAD_COMPLETED USER_LOGOUT".split()
        session = uuid.uuid4().hex
        i = 0
        while True:
            if args.log:
                try:
                    box.read(args.log, config)
                except OSError as err:
                    logging.warning("Log unavailable: %s", err)
                if i % 15 == 0:
                    box.append(
                        [sample(config["device_id"], "HEARTBEAT", session, config)]
                    )
            else:
                if not i:
                    session = uuid.uuid4().hex
                stage = stages[i]
                batch = []
                for d in range(1, 6):
                    details = (
                        {"duration_seconds": 2, "pending_bytes": 0}
                        if stage == "UPLOAD_COMPLETED"
                        else {}
                    )
                    batch.append(sample(d, "HEARTBEAT", session, config))
                    batch.append(
                        dict(
                            sample(d, stage, session, config, **details),
                            user_id=10 + d,
                            task_id=d,
                        )
                    )
                box.append(batch)
            i = i + 1 if args.log else (i + 1) % len(stages)
            await asyncio.sleep(2)

    async def deliver():
        delay = 1
        while True:
            try:
                n = await box.flush(send)
                if n:
                    logging.info("Delivered %d events", n)
                delay = 1
                if not n:
                    await asyncio.sleep(1)
            except (OSError, ValueError, KeyError) as err:
                logging.warning("Delivery deferred: %s", err)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)

    try:
        await asyncio.gather(produce(), deliver())
    finally:
        box.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--log", type=Path)
    mode.add_argument("--simulate", action="store_true")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--cache", default="collector.db")
    parser.add_argument("--api", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--retry-blocked", action="store_true")
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    try:
        asyncio.run(run(parser.parse_args()))
    except KeyboardInterrupt:
        pass
