# SentinelAI — AI-Powered Incident Response Agent

## The problem

An error-rate alert tells engineers that requests are failing. To find out why, they often have to compare application logs, service metrics, database activity and recent deployments. Two incidents can trigger the same alert and require very different fixes.

## The solution

SentinelAI detects backend incidents with Prometheus and uses a LangGraph agent to investigate them. The agent gathers evidence through read-only tools, identifies a likely cause and recommends what an engineer should check next. Built-in rules guide the investigation by default. In optional AI mode, a language model chooses the next tool based on earlier findings.

The demo uses a local Go payment API to reproduce three failures. An exhausted database connection pool and a faulty release trigger the same error-rate alert. A slow payment provider shows why latency matters even when requests succeed.

![Dashboard showing a measured pool exhaustion incident in rules mode](dashboard.jpg)

[Learn the code and practise the interview](INTERVIEW.md) · [Alert rules](monitor/rules.yml) · [Investigation graph](agent/investigate.py)

## Free interactive replay

Open [pages/index.html](pages/index.html) locally in a browser after cloning, or deploy this directory as Cloudflare Workers Static Assets with the included wrangler.jsonc. The page replays three measured rules-mode runs. Use the timeline to compare the failure and recovery. The public build contains only synthetic lab observations. It has no backend endpoints, credentials or live model calls.

## Run the full lab on Windows

Install Git for Windows and Docker Desktop with Linux containers. Start Docker Desktop and wait for the engine. In PowerShell run

```powershell
Set-Location D:\
git clone https://github.com/sAm-23-eer/SentinelAI.git
Set-Location D:\SentinelAI
docker compose up -d --build
docker compose ps
Start-Process http://localhost:8000
```

No host Go or Python installation is needed. The repository lives on D. Docker stores its images and volumes in its own configured location. If you already cloned the repo, enter the folder and run `git pull --ff-only` instead of cloning again.

1. Wait for **Healthy** and a few baseline samples. Two background clients send synthetic POST requests. No real payments are processed.
2. Choose **Database pool exhaustion** and click **Run incident**. Allow about 20–30 seconds. Watch Pending turn to Firing.
3. Expand the evidence. Compare the 503 log with InUse, MaxOpenConnections and WaitCount. Export the incident as JSON.
4. Click **Restore service**. Wait until Healthy before starting another experiment. An open incident becomes resolved when its firing alert clears. Reports persist in a named volume.

| Experiment | Actual effect in the lab | Evidence to look for |
|---|---|---|
| Database pool exhaustion | Hold four real SQLite connections until reset | 503, acquisition timeout, 4/4 busy |
| Faulty release | Simulate a new build that rejects the currency field | 500, encoder errors, v1.1 deployment metadata |
| Slow authorisation | Add 2.3 seconds to the upstream step | HTTP 200, high mean latency, warning log |

Open [dashboard](http://localhost:8000), [agent API](http://localhost:8000/docs), [Prometheus alerts](http://localhost:9090/alerts), [raw metrics](http://localhost:8080/metrics) or [recent logs](http://localhost:8080/logs).

## How the investigator works

```mermaid
flowchart TD
  A[Go payment API] -->|Metrics| B[Prometheus rules]
  B -->|Poll firing alerts| C[Python monitor]
  C --> D[LangGraph decision]
  D -->|Choose a tool| E[Read evidence]
  E -->|Logs, pool, deployment| A
  E -->|Rates and resources| B
  E -->|Observation| D
  D -->|Report| F[SQLite history]
  F --> G[Dashboard and JSON]
```

**Rules mode** runs by default without a key. It uses a deterministic decision tree inside LangGraph. **LLM mode** sends the alert and accumulated tool results to the configured OpenAI model. The model chooses a function on each turn, then sees its result before choosing again. No scenario name is supplied. Seven distinct read-only checks bound the investigation. The report function becomes available after two observations. A model error invokes the labelled rules fallback. Model output is a hypothesis for human review.

Optional paid mode only. To opt in, set SENTINEL_OPENAI_API_KEY in the local .env file. API usage can incur charges. Keep .env private and use synthetic data only.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
docker compose up -d --force-recreate agent
```

Choose a tool-capable model available to your account using MODEL. Verify the **individual report** says LLM. To return to rules mode clear SENTINEL_OPENAI_API_KEY in .env and the shell, then recreate the agent.

## Detection and storage

Prometheus scrapes every 2 seconds. Recording rules calculate 12-second rates. The demo fires above 10% errors or 2,000 ms mean latency for 8 seconds, or after 8 seconds of failed scrapes. CPU above 90% of one core needs 2 minutes. The short demo windows make repeated experiments practical. CPU and RSS are Linux process metrics. The Go log collector keeps the latest 80 events and emits JSON to stdout. The log tool reads the last five.

A unique SQLite key combines alert labels with Prometheus activeAt. Repeated polls do not launch duplicate investigations. A later recurrence gets a fresh incident. The dashboard shows the latest 30 reports and 90 monitor samples. Go's in-memory SQLite pool is separate from the Python report database.

## Verification and troubleshooting

```powershell
docker compose logs --tail 40 agent api prometheus
docker compose exec agent python -m unittest -v
docker compose exec agent python smoke.py
docker compose down
```

The build runs Go tests. The smoke test expects a healthy rules-mode lab, runs all three failures sequentially and restores service after each. Allow a few minutes. The model unit test uses scripted API responses. Skip live model trials for a fully free run.

If telemetry is unavailable, check [targets](http://localhost:9090/targets) and the service logs. If a port is busy, change only the host port in compose.yaml. For example, use `127.0.0.1:8001:8000` and open port 8001. Run `docker compose up -d --build` after changes.

**Scope** — single-instance, localhost-only learning lab. The lab header is a guard against accidental requests, not authentication. Do not expose these ports publicly. A healthy status means no current alert, not proof that every request succeeds. The payment handler runs a SQLite probe, no money changes hands. Deployment and provider faults are simulated. No automatic remediation, external paging or production availability guarantee.
