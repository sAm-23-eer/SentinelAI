"""Exercise all scenarios against a running local rules-mode stack."""

import time
from urllib.request import Request
from investigate import read

ROOT = "http://127.0.0.1:8000"


def wait(check):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        state = read(ROOT + "/state")
        if check(state):
            return state
        time.sleep(2)
    raise TimeoutError("Last status: " + state["status"])


def change(mode):
    read(Request(ROOT + "/lab/" + mode, data=b"", headers={"X-Lab": "local"}))


def main():
    for mode, alert, phrase in [
        ("pool", "PaymentErrors", "connections"),
        ("release", "PaymentErrors", "encoding"),
        ("slow", "SlowPayments", "authorisation"),
    ]:
        state = wait(lambda s: s["status"] == "Healthy")
        if state["engine"] != "Rules" or state["mode"] != "healthy":
            raise RuntimeError(
                "Start with Rules mode and restore service before testing."
            )
        previous = {c["id"] for c in state["cases"]}
        try:
            change(mode)
            row = wait(
                lambda s: (
                    s["cases"]
                    and s["cases"][0]["id"] not in previous
                    and s["cases"][0]["report"]
                )
            )["cases"][0]
            assert row["alert"] == alert and phrase in row["report"]["cause"], row
        finally:
            change("healthy")
        wait(lambda s: s["status"] == "Healthy" and s["cases"][0]["resolved"])
        print(mode, "passed", flush=True)


if __name__ == "__main__":
    main()
