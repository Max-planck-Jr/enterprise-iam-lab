"""Offline acceptance checks for the AI discovery lab."""

from argparse import Namespace
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ai_discovery import DEMO, assess, collect, render, review
from ai_sources import REGISTRY, fortinet, inventory, list_agents, registered

ORG = "https://example.okta.com"
BEFORE = inventory(DEMO / "before.csv")
AFTER = inventory(DEMO / "after.csv")
BOT = BEFORE["endpoint", "device-07", "a3"]


class Discovery(unittest.TestCase):
    def test_synthetic_walkthrough(self):
        first, second = collect(Namespace(mode="demo"))
        for page, count in [(first, 4), (second, 1)]:
            self.assertEqual(sum(r["agent"] for r in page["rows"]), 3)
            self.assertEqual(sum(r["attention"] for r in page["rows"]), count)
            self.assertEqual(sum(x[2] for x in page["network"]), 3)
        self.assertEqual(first["rows"][0]["status"], "Shadow agent")
        self.assertIn("Review consent", [r["status"] for r in second["rows"]])
        self.assertIn(["wlpDemo9", "STAGED", "Needs mapping"], second["registrations"])

    def test_classification(self):
        for source in ["oauth", "mcp", "signal"]:
            self.assertNotEqual(assess(replace(BOT, source=source))[0], "Shadow agent")
        self.assertEqual(assess(replace(BOT, decision="pending"))[0], "Potential shadow")
        self.assertEqual(assess(replace(BOT, state="disabled", owner="SOC", access="?"))[0], "Verify removal")
        self.assertEqual(assess(replace(BOT, decision="approved", owner="SOC", allowed="?"))[0], "Incomplete")
        self.assertEqual(assess(replace(BOT, decision="approved"))[0], "Missing owner")
        self.assertEqual(assess(replace(BOT, decision="approved", owner="SOC", allowed="Files.Read"))[0], "Excess access")

    def test_no_closure_by_missing_or_reused_evidence(self):
        old = {BOT.key: BOT}
        self.assertEqual(review({}, old, None)[0]["status"], "Missing evidence")
        for changed in [replace(AFTER[BOT.key], observed_at=BOT.observed_at),
                        replace(AFTER[BOT.key], evidence=BOT.evidence)]:
            self.assertEqual(review({changed.key: changed}, old, None)[0]["status"], "Repeat check")
        other = replace(BOT, instance="different")
        self.assertEqual(len(review({other.key: other}, old, None)), 2)

    def test_policy_change_and_active_registration_require_review(self):
        new = replace(AFTER[BOT.key], decision="approved", state="active", okta_id="id1")
        self.assertEqual(review({BOT.key: new}, {BOT.key: BOT}, {})[0]["status"], "Policy changed")
        denied = replace(new, decision="denied", state="disabled")
        row = review({BOT.key: denied}, {}, {"id1": "ACTIVE"})[0]
        self.assertEqual(row["status"], "Check registration")

    def test_reject_bad_inventory(self):
        source = (DEMO / "before.csv").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "in.csv"
            for bad in [source + source.splitlines()[1], source.replace("active", "invalid"),
                        source.replace("10:00:00Z", "10:00:00"), source.replace("reports.read", ""),
                        source.replace("record_id", "name"), source.replace("2026-", "2999-")]:
                path.write_text(bad)
                with self.assertRaises(ValueError):
                    inventory(path)

    def test_safe_report(self):
        pages = collect(Namespace(mode="demo"))
        pages[0]["rows"][0]["label"] = "</script><img src=x>"
        html = render(pages, True)
        self.assertNotIn("<img", html)
        self.assertNotIn("innerHTML", html)
        self.assertNotIn("REPORT_DATA", html)
        self.assertIn("default-src 'none'", html)

    def test_network_is_activity_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "logs.csv"
            path.write_text("appcat,app,action,user\nGenAI,App,pass,private\nGenAI,App,pass,private\n"
                            "GenAI,App,block,private\nGenAI,App,other,private\nWeb,App,pass,private\n")
            page, = collect(Namespace(mode="review", inventory=None, previous=None, okta=None, fortinet=path))
            self.assertEqual(page["rows"], [])
            self.assertIsNone(page["registrations"])
            self.assertEqual(page["skipped"], 1)
            self.assertNotIn("private", str(page))
            self.assertEqual(page["network"], [["App", "Allowed", 2], ["App", "Blocked", 1], ["App", "Unknown", 1]])
            path.write_text("name,data\n")
            with self.assertRaises(ValueError):
                fortinet(path)
            log = path.with_suffix(".log")
            log.write_text('msg="appcat=GenAI app=Fake" appcat="Web" action=pass\n'
                           'appcat="GenAI" app="Protocol.MCP" action="block" prompt="private"\n')
            self.assertEqual(fortinet(log), ({("Protocol.MCP", "Blocked"): 1}, 1))

    def test_registry_auth(self):
        with patch("ai_sources.load_config", return_value={"okta_org": ORG}), \
                patch("ai_sources.request_token") as token:
            proof = Mock()
            proof.call.return_value = {"data": [], "_links": {}}
            token.return_value = ({"access_token": "fixture"}, proof)
            self.assertEqual(registered("ignored"), {})
            self.assertEqual(token.call_args.kwargs["scopes"], ("okta.aiAgents.read",))
            self.assertEqual(proof.call.call_args.kwargs["authorization"], "DPoP fixture")

    def test_registry_pages(self):
        url = ORG + REGISTRY + "?after=two"
        for header in [True, False]:
            def request(method, address, authorization, response_headers):
                self.assertEqual(method, "GET")
                if address == url:
                    return {"data": [{"id": "two", "status": "STAGED"}], "_links": {}}
                if header:
                    response_headers["Link"] = f'<{url}>; rel="next"'
                return {"data": [{"id": "one", "status": "ACTIVE"}], "_links": {} if header else {"next": url}}
            self.assertEqual(list_agents(ORG, "token", request), {"one": "ACTIVE", "two": "STAGED"})

    def test_registry_fail_closed(self):
        for link in ["https://other.example" + REGISTRY + "?after=2", ORG + "/users?after=2",
                     ORG + REGISTRY + "?limit=200", 4]:
            request = Mock(return_value={"data": [], "_links": {"next": link}})
            with self.assertRaises(ValueError):
                list_agents(ORG, "token", request)
            request.assert_called_once()


if __name__ == "__main__":
    unittest.main()
