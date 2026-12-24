import asyncio, json, os, sqlite3, time, logging
from contextlib import asynccontextmanager, closing
from collections import deque
from urllib.request import Request
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from investigate import API, PROM, KEY, investigate, metrics, read

STORE = os.getenv("STORE", "history.db")
samples = deque(maxlen=90)
status = "Connecting"
mode = "healthy"
tasks = set()


def sql(query, args=()):
    with closing(sqlite3.connect(STORE)) as db, db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(query, args).fetchall()]


def initialize():
    sql("""CREATE TABLE IF NOT EXISTS incidents(
    id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE, alert TEXT, severity TEXT,
    started INTEGER, resolved INTEGER, report TEXT)""")


async def run(case):
    try:
        result = await asyncio.to_thread(investigate, case["alert"])
        sql(
            "UPDATE incidents SET report=? WHERE id=?", (json.dumps(result), case["id"])
        )
    except Exception:
        logging.exception("Investigation interrupted")


def schedule(case):
    task = asyncio.create_task(run(case))
    tasks.add(task)
    task.add_done_callback(tasks.discard)


def reconcile(alerts, now):
    active = set()
    for item in alerts:
        if item["state"] != "firing":
            continue
        labels = item["labels"]
        name = labels["alertname"]
        fp = json.dumps([labels, item["activeAt"]], sort_keys=True)
        active.add(fp)
        rows = sql(
            "INSERT OR IGNORE INTO incidents(fingerprint,alert,severity,started) VALUES(?,?,?,?) RETURNING *",
            (fp, name, labels["severity"], now),
        )
        for row in rows:
            schedule(row)
    for row in sql("SELECT id,fingerprint FROM incidents WHERE resolved IS NULL"):
        if row["fingerprint"] not in active:
            sql("UPDATE incidents SET resolved=? WHERE id=?", (now, row["id"]))


async def monitor():
    global status
    while True:
        try:
            m = await asyncio.to_thread(metrics)
            alerts = (await asyncio.to_thread(read, PROM + "/api/v1/alerts"))["data"][
                "alerts"
            ]
            now = int(time.time())
            if "up" not in m:
                raise ValueError("waiting for scrape")
            samples.append({**m, "time": now})
            reconcile(alerts, now)
            status = (
                "Firing"
                if any(x["state"] == "firing" for x in alerts)
                else "Pending"
                if alerts
                else "Healthy"
                if m["up"]
                else "API down"
            )
        except Exception as exc:
            status = "Telemetry unavailable"
            logging.warning("Monitor: %s", exc)
        await asyncio.sleep(2)


async def traffic():
    while True:
        try:
            await asyncio.to_thread(read, Request(API + "/payments", data=b""), 4)
        except OSError:
            pass
        await asyncio.sleep(0.5)


@asynccontextmanager
async def lifespan(app):
    initialize()
    for case in sql(
        "SELECT * FROM incidents WHERE report IS NULL AND resolved IS NULL"
    ):
        schedule(case)
    workers = [asyncio.create_task(job()) for job in (monitor, traffic, traffic)]
    yield
    for t in workers + list(tasks):
        t.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/state")
async def state():
    rows = sql("SELECT * FROM incidents ORDER BY id DESC LIMIT 30")
    for r in rows:
        r["report"] = json.loads(r["report"]) if r["report"] else None
    return dict(
        status=status,
        mode=mode,
        engine="LLM" if KEY else "Rules",
        samples=list(samples),
        cases=rows,
    )


@app.post("/lab/{scenario}")
async def change(scenario: str, x_lab: str = Header("")):
    global mode
    if x_lab != "local" or scenario not in ("pool", "slow", "healthy", "release"):
        raise HTTPException(400)
    try:
        mode = await asyncio.to_thread(
            read,
            Request(API + "/lab/" + scenario, data=b"", headers={"X-Lab": "local"}),
        )
    except OSError:
        raise HTTPException(503, "API unreachable")
    return mode
