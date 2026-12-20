"""Run with python tests/verify_ai_agents.py. No external service or tenant required."""

import http.client
import json
from pathlib import Path
import re
import sys
import tempfile
from threading import Thread
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ai_agents import Server
from ai_discovery import review
from ai_runtime import AGENTS, Lab, MODEL
from ai_sources import inventory


class AgentChecks(unittest.TestCase):
    def setUp(self):
        self.lab = Lab()

    def ask(self, agent, goal, person="alex"):
        return self.lab.act(agent, person, "ask", goal)

    def test_examples(self):
        for agent in AGENTS.values():
            for goal in agent.prompts:
                self.assertIsNotNone(MODEL.predict(goal))
        self.assertEqual(MODEL.predict("Please compare our revenue across quarters"), "trend")
        self.assertEqual(MODEL.predict("How many vacation days remain?"), "leave")
        self.assertIsNone(MODEL.predict("What is the weather?"))
        self.assertIsNone(MODEL.predict("Delete my employee profile"))

    def test_report_and_role(self):
        result = self.ask("finance", "Compare quarterly revenue")
        self.assertIn("10.0%", result["message"])
        self.assertEqual(self.ask("finance", "Show my employee profile")["result"], "Denied")
        self.assertEqual(self.ask("finance", "What is our revenue?", "robin")["result"], "Denied")
        self.lab.act("finance", "alex", "withdraw")
        self.assertEqual(self.ask("finance", "Compare quarterly revenue")["result"], "Denied")
        self.lab.act("finance", "alex", "restore")
        self.assertIn("1,375,000", self.ask("finance", "Show the latest Finance report")["message"])

    def test_self_only_and_revoke(self):
        goal = "Check my leave balance"
        self.assertEqual(self.ask("hr", goal)["result"], "Denied")
        self.lab.act("hr", "alex", "delegate")
        self.assertIn("16 days", self.ask("hr", goal)["message"])
        self.assertIn("Sam Lee", self.ask("hr", "Who is my manager?")["message"])
        self.assertEqual(self.ask("hr", goal, "robin")["result"], "Denied")
        self.lab.act("hr", "robin", "delegate")
        self.assertIn("10 days", self.ask("hr", goal, "robin")["message"])
        for request in ("List all employees", "Show Robin profile", "Compare quarterly revenue"):
            self.assertEqual(self.ask("hr", request)["result"], "Denied")
        self.lab.act("hr", "alex", "revoke")
        self.assertEqual(self.ask("hr", goal)["result"], "Denied")
        self.assertEqual(self.ask("hr", goal, "robin")["result"], "Allowed")

    def test_shadow_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "agents.csv"

            def capture():
                path.write_bytes(self.lab.export().encode())
                return inventory(path)

            self.assertEqual(len(capture()), 2)
            self.assertEqual(self.ask("shadow", "Weather?")["result"], "Clarify")
            self.assertEqual(self.lab.state()["observed"], 2)
            goal = "Compare quarterly revenue"
            self.assertEqual(self.ask("shadow", goal)["result"], "Denied")
            pending = capture()
            self.assertEqual(review(pending, {}, None)[0]["status"], "Potential shadow")
            with self.assertRaises(ValueError):
                self.lab.act("shadow", "alex", "disable")
            self.lab.act("shadow", "alex", "deny")
            denied = capture()
            self.assertEqual(review(denied, pending, None)[0]["status"], "Shadow agent")
            self.assertEqual(self.ask("shadow", goal)["result"], "Denied")
            self.lab.act("shadow", "alex", "disable")
            self.assertEqual(self.ask("shadow", goal)["steps"], ["Launch blocked"])
            rows = review(capture(), denied, None)
            self.assertEqual({row["status"] for row in rows}, {"Within policy", "Contained"})
            self.assertIn("Contained", self.lab.export(html=True))

    def test_no_prompt_retention(self):
        for _ in range(55):
            self.ask("finance", "Compare quarterly revenue PRIVATE_EXAMPLE")
        self.assertEqual(len(self.lab.events), 50)
        self.assertNotIn("PRIVATE_EXAMPLE", json.dumps(self.lab.state()) + self.lab.export(html=True))
        for action in ("delegate", "restore", "deny", "disable"):
            with self.assertRaises(ValueError):
                self.lab.act("shadow", "alex", action)


class HttpChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = Server()
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def call(self, path, body=None, headers=None, status=200):
        client = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            client.request("GET" if body is None else "POST", path,
                           None if body is None else json.dumps(body), headers or {})
            response = client.getresponse()
            self.assertEqual(response.status, status)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.read().decode()
        finally:
            client.close()

    def test_lab(self):
        token = re.search('name="lab-token" content="([^"]+)"', self.call("/"))[1]
        headers = {"Content-Type": "application/json", "Origin": self.server.origin, "X-Lab-Token": token}
        payload = dict(agent="finance", person="alex", action="ask", goal="Compare quarterly revenue")
        for key in ("Origin", "X-Lab-Token", "Host"):
            self.call("/act", payload, {**headers, key: "untrusted.invalid"}, 403)
        self.call("/act", dict(payload, scope="hr.self.read"), headers, 400)
        self.call("/act", dict(payload, person="other"), headers, 400)
        self.call("/act", dict(payload, goal="x" * 5000), headers, 400)
        self.call("/../secrets/okta.json", status=404)
        self.assertEqual(json.loads(self.call("/state"))["events"], [])
        self.assertIn("10.0%", self.call("/act", payload, headers))
        self.assertIn("Local runtime", self.call("/report"))
        self.assertIn("reports.read", self.call("/inventory.csv"))
        self.assertIn("function draw", self.call("/app.js"))
        self.assertIn("nav", self.call("/style.css"))
        self.assertEqual(json.loads(self.call("/act", {"action": "reset"}, headers))["state"]["events"], [])


if __name__ == "__main__":
    unittest.main()
