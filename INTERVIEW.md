# Learn SentinelAI by following one payment

Start the stack with the [Windows instructions](README.md). Spend five minutes on each step. Keep the dashboard open alongside the code.

## 1. What is the server doing?

A client sends `POST /payments`. Go's HTTP router finds the payment function. The handler simulates a little work and asks SQLite to run `SELECT 1`. This tiny query checks whether a database connection is available. Success returns HTTP 200. The Go service also exposes example users and orders and a liveness endpoint. The payment route is the one under observation.

Open [api/main.go](api/main.go) and read `routes`, then `payment`. The browser is only the control panel. Two Python tasks in [server.py](agent/server.py) keep sending test payments even if you close the tab. Stop the stack when you finish.

**Try it in a second PowerShell window**

```powershell
Invoke-RestMethod -Method Post http://localhost:8080/payments
Invoke-RestMethod http://localhost:8080/db
Invoke-RestMethod http://localhost:8080/metrics
```

## 2. Why can a running server fail?

Imagine four checkout counters. Every customer needs one counter. If all four are occupied and nobody leaves, a new customer waits. A database pool works similarly. Go can reuse its four open connections, but each must be returned after use.

Click **Run incident** with database pool exhaustion selected. In `change` the lab borrows four connections and keeps them. A new payment waits up to 180 ms for its database operation. The deadline expires and the handler returns HTTP 503. The process is still alive, so `GET /health` can succeed at the same time. This is the difference between process liveness and a working business operation.

A real test run showed 4 connections in use, 0 idle, a cumulative wait count of 30 and roughly 228 ms mean payment latency at one sample. The wait count includes earlier waits. It does not mean 30 requests are currently queued. The extra latency includes simulated processing before the database call. These are lab observations, not performance targets.

## 3. How does SentinelAI know something is wrong?

A **log** describes one event, such as a 503 at a particular time. A **metric** measures something repeatedly. A counter accumulates events. A gauge can rise or fall, like the number of busy connections.

Prometheus pulls the metrics endpoint. Open [rules.yml](monitor/rules.yml). If there are 20 failed payments among 100 completed payments in a window, the error percentage is 20%. Prometheus uses rates over 12 seconds so old errors do not permanently poison the result. The mean latency is elapsed seconds per second divided by completed requests per second, then multiplied by 1,000.

The error condition must remain true for 8 seconds. A brief spike may enter pending and then disappear. A sustained one fires. Scraping, evaluation and polling add delay. There is no guarantee the dashboard changes exactly eight seconds after the click.

## 4. Where does the AI enter?

Read `monitor` and `reconcile` in [server.py](agent/server.py). A poll of Prometheus finds a firing alert. SQLite records a unique incident. Background work starts, leaving the UI available.

Open [investigate.py](agent/investigate.py). A graph is a set of steps connected by decisions. Here the state contains the alert, observations, next tool and eventual report.

1. **Decide** receives PaymentErrors. A model might request `get_server_logs`.
2. **Observe** executes the matching Python function and saves its output. The model does not access the database directly.
3. **Decide again** sees a timeout. It might request `get_database_status`. An encoding error would make `get_recent_deployments` useful instead.
4. **Report** returns a likely cause and an action. The UI shows the actual tool results separately so the engineer can challenge the recommendation.

No key means a programmed decision tree chooses the checks. With a key the model chooses them using function calling. The graph runs in both modes. If a model call fails the report labels the fallback. A scripted model test verifies the protocol. It cannot measure how often a real model diagnoses the right cause.

## 5. What counts as proof?

A timeout alone might be a slow query or network problem. Four occupied connections, no idle slots, repeated timeouts and a growing wait count support pool saturation. They do not by themselves identify a leak. To find the underlying reason, inspect transaction duration, connection ownership and missing cleanup paths.

Click **Restore service**. The lab closes the held connections. Payments succeed again. The moving error window takes time to clear, then the incident is marked resolved. Repeat with a faulty release. Both trigger PaymentErrors, but only one shows the full pool. The slow provider exercise shows why error rate alone misses a failure that returns HTTP 200.

## 6. A 45-second interview answer

> I built a local incident-response lab for a Go payment API. I wanted to see whether two failures that trigger the same alert could be distinguished with evidence. Prometheus detects sustained errors or latency. A Python monitor deduplicates alerts and starts a LangGraph investigation. In model mode it chooses read-only checks based on earlier results. In one test I held all four SQLite connections. Requests timed out with 503s, and the report showed a full pool and waiting requests. A simulated release produced 500s with encoder errors instead. I kept recovery manual so the engineer can verify the diagnosis before acting.

Only claim a live model demonstration after running it with your own key. Be ready to explain how you used coding assistance, which parts you verified and which design changes you would make yourself.

## Follow-up questions worth practising

| Interviewer | What to explain |
|---|---|
| Why use Go and Python? | Go handles concurrent HTTP requests and exposes pool statistics. Python hosts LangGraph and asynchronous monitoring. Separating them also lets the agent observe a stopped API. |
| Why a mutex? | Multiple handlers update shared counters and log slices. A lock protects those updates. The query runs outside the lock so requests can overlap. |
| Is this exactly-once execution? | No. A unique label and start-time key suppresses repeated polls. A crash before report persistence can trigger another investigation on restart. |
| Why poll? | It keeps the lab small. Production could use Alertmanager webhooks with grouping, routing and retries. |
| Why not just use rules? | Rules are cheap and reproducible for known failures. Adaptive checks can explore less familiar combinations. Compare both on the same labelled incidents before claiming an improvement. |
| What could an LLM get wrong? | It might mistake correlation for causation or invent a fix. Limit its tools, show original evidence, redact sensitive data and require human review. |
| What would you improve? | Add latency histograms for p95, traces for individual calls, authenticated controls, durable logs, and an evaluation set with unknown or overlapping faults. |
| How would you measure success? | Record time to detection, time to report, accuracy against known scenarios, false alarms, tool-call count and model cost separately. |

**Final exercise** — change the error hold time in the rules file from 8s to 20s, restart Prometheus and repeat the pool experiment. Predict the timing difference first. Revert your change after testing.
