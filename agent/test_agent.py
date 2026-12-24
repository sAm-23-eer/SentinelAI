import unittest, tempfile, json
from unittest.mock import patch
import investigate as inv
import server


class AgentTest(unittest.TestCase):
    def test_tool_loop(self):
        calls = []

        def respond(request, timeout):
            body = json.loads(request.data)
            state = json.loads(body["messages"][-1]["content"])
            self.assertEqual(list(state["observations"]), calls)
            name = ["get_server_logs", "get_database_status", "report"][len(calls)]
            self.assertIn(name, [t["function"]["name"] for t in body["tools"]])
            calls.append(name)
            return {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": name,
                                        "arguments": json.dumps(
                                            {"cause": "full", "action": "inspect"}
                                        ),
                                    }
                                }
                            ]
                        }
                    }
                ]
            }

        with (
            patch.object(inv, "KEY", "fake"),
            patch.object(inv, "read", respond),
            patch.dict(
                inv.TOOLS,
                {
                    "get_server_logs": lambda: [],
                    "get_database_status": lambda: {"InUse": 4},
                },
            ),
        ):
            result = inv.investigate("PaymentErrors")
            self.assertEqual(result["mode"], "LLM")
            self.assertEqual(result["cause"], "full")
            self.assertEqual(len(calls), 3)

    def test_fallback(self):
        with (
            patch.object(inv, "KEY", "fake"),
            patch.object(inv, "model", side_effect=TimeoutError),
            patch.dict(
                inv.TOOLS,
                {
                    "get_server_logs": lambda: [
                        {"Message": "Database connection timeout"}
                    ],
                    "get_database_status": lambda: {
                        "InUse": 4,
                        "MaxOpenConnections": 4,
                    },
                    "get_api_error_rate": lambda: 99,
                },
            ),
        ):
            result = inv.investigate("PaymentErrors")
            self.assertIn("Rules", result["mode"])
            self.assertIn("All 4", result["cause"])

    def test_lifecycle(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(server, "STORE", d + "/a.db"),
            patch.object(server, "schedule") as schedule,
        ):
            server.initialize()
            alert = {
                "labels": {"alertname": "PaymentErrors", "severity": "critical"},
                "state": "pending",
                "activeAt": "a",
            }
            server.reconcile([alert], 1)
            schedule.assert_not_called()
            alert["state"] = "firing"
            server.reconcile([alert], 2)
            server.reconcile([alert], 3)
            schedule.assert_called_once()
            server.reconcile([], 4)
            alert["activeAt"] = "b"
            server.reconcile([alert], 5)
            self.assertEqual(
                server.sql("select resolved from incidents order by id"),
                [{"resolved": 4}, {"resolved": None}],
            )
