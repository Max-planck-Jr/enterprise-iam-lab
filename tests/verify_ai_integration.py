"""Okta registry and ISPM boundaries, without live credentials or external calls."""

import http.client
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ai_agents import Server
from ai_ispm import HEADER, ROUTE, Inbox, Receiver, secret
from ai_okta import Registry, NAMES, LabError, READ, MANAGE
from ai_runtime import Lab
from import_employee import call, ApiError

ORG = "https://example.okta.com"


def agent(key="finance", status="ACTIVE", identifier="wlp123"):
    return {"id": identifier, "profile": {"name": NAMES[key]}, "status": status}


class RegistryChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.settings("okta", "workforce")
        self.settings("ai-registrar", "writer")
        self.token = self.enter("request_token", ({"access_token": "fixture", "expires_in": 600}, None))
        self.enter("load_signing_key", object())
        self.http = self.enter("call", None)
        self.reader = Registry(self.root)

    def enter(self, name, result):
        context = patch("ai_okta." + name, return_value=result)
        self.addCleanup(context.stop)
        return context.start()

    def settings(self, name, client, origin=ORG):
        (self.root / (name + ".json")).write_text(json.dumps(dict(
            okta_org=origin, client_id=client, key_id="example", private_key_file="demo.pem")))

    def test_reader_selection(self):
        self.assertEqual(self.reader.client["settings_file"], "okta.json")
        self.settings("ai-okta", "dedicated-reader")
        client = Registry(self.root).client
        self.assertEqual(client["settings_file"], "ai-okta.json")
        self.assertEqual(client["client_id"], "dedicated-reader")
        self.token.assert_not_called()

    def test_preview_stage_link_and_repeat(self):
        self.http.side_effect = [{"data": [], "_links": {}}, {"data": [], "_links": {}},
                                 agent(status="STAGED"), agent(status="STAGED"), agent(status="STAGED")]
        self.assertEqual(self.reader.stage("finance"), "WOULD_STAGE")
        self.assertEqual(self.token.call_args.kwargs["scopes"], READ)
        self.assertEqual(self.reader.stage("finance", True), "CREATED STAGED")
        self.assertEqual(self.token.call_args.kwargs["scopes"], MANAGE)
        self.assertEqual(self.reader.stage("finance", True), "ALREADY_LINKED STAGED")
        self.assertEqual([c.args[0] for c in self.http.call_args_list], ["GET", "GET", "POST", "GET", "GET"])
        self.assertEqual(Registry(self.root).ids, {"finance": "wlp123"})
        self.assertNotIn("fixture", (self.root / "agent-finance.json").read_text())

    def test_reject_duplicate_shadow_and_wrong_tenant(self):
        self.http.return_value = {"data": [agent()], "_links": {}}
        with self.assertRaises(LabError):
            self.reader.stage("finance", True)
        with self.assertRaises(LabError):
            self.reader.stage("shadow", True)
        self.assertEqual(self.http.call_count, 1)
        self.settings("ai-okta", "reader", "https://other.example.com")
        with self.assertRaises(LabError):
            Registry(self.root)

    def test_ambiguous_creation(self):
        self.http.side_effect = [{"data": [], "_links": {}}, LabError("timeout")]
        for _ in range(2):
            with self.assertRaises(LabError):
                self.reader.stage("finance", True)
        self.assertEqual(self.http.call_count, 2)
        self.http.side_effect = None
        self.http.return_value = agent(status="STAGED")
        self.reader.link("finance", "wlp123")
        self.assertFalse((self.root / "agent-finance.pending").exists())

    def test_gate_each_request_and_report(self):
        self.http.return_value = agent()
        self.reader.link("finance", "wlp123")
        lab = Lab(self.reader)
        def run(key="finance"):
            return lab.act(key, "alex", "ask", "Compare quarterly revenue")
        self.assertEqual(run()["result"], "Allowed")
        self.assertIn("wlp123", lab.export())
        self.assertEqual(run("hr")["result"], "Denied")
        self.assertEqual(run("shadow")["result"], "Denied")
        self.assertEqual(self.http.call_count, 2)
        for record in [agent(status="INACTIVE"), agent(status="STAGED"), agent(identifier="wlp234"), agent("hr")]:
            self.http.return_value = record
            self.assertEqual(run()["result"], "Denied")
            self.assertIn("Registry blocked", lab.export(html=True))
        self.http.side_effect = ApiError("GET", ORG, 403)
        self.assertIn("UNAVAILABLE", run()["message"])
        self.assertNotIn("fixture", json.dumps(lab.state()))

    def test_connected_session_reset_keeps_registry_and_inbox(self):
        self.http.return_value = agent(status="STAGED")
        self.reader.link("finance", "wlp123")
        inbox = Inbox(ORG, self.reader.ids)
        inbox.accept(event())
        with Server(0, self.reader, inbox) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def post(payload):
                    client = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        client.request("POST", "/act", json.dumps(payload),
                                       {"X-Lab-Token": server.token, "Origin": server.origin,
                                        "Content-Type": "application/json"})
                        response = client.getresponse()
                        self.assertEqual(response.status, 200)
                        return json.loads(response.read())
                    finally:
                        client.close()
                state = post({"action": "reset"})["state"]
                self.assertTrue(state["okta"])
                self.assertEqual(state["ispm"]["issues"][0]["agent"], "finance")
                request = dict(action="ask", agent="finance", person="alex", goal="Compare quarterly revenue")
                self.assertEqual(post(request)["response"]["result"], "Denied")
                self.http.return_value = agent(status="ACTIVE")
                self.assertEqual(post(request)["response"]["result"], "Allowed")
            finally:
                server.shutdown()
                thread.join()

    def test_created_body_is_opt_in(self):
        with patch("import_employee.HTTP.open") as http:
            response = http.return_value.__enter__.return_value
            response.status = 201
            response.read.side_effect = BytesIO(b'{"id":"wlp123"}').read
            self.assertIsNone(call("POST", ORG, expected=(201,)))
            self.assertEqual(call("POST", ORG, expected=(201,), decode_created=True), {"id": "wlp123"})


def event():
    return dict(id="fixture", source="Okta ISPM", type="issue.created",
                eventData=dict(severity="High", affectedEntity=dict(
                    type="Account", sourceProductName="Okta", sourceProductTenant="example.okta.com",
                    displayName="private@example.org", idInService="wlp123")))


class HookChecks(unittest.TestCase):
    def setUp(self):
        self.inbox = Inbox(ORG, {"finance": "wlp123"})

    def test_http_and_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = secret(Path(tmp))
            self.assertEqual(secret(Path(tmp)), key)
        with Receiver(0, self.inbox, key) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def post(path, value, body):
                    client = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=4)
                    try:
                        client.request("POST", path, json.dumps(body), {HEADER: value, "Content-Type": "application/json"})
                        return client.getresponse().status
                    finally:
                        client.close()
                self.assertEqual(post(ROUTE, "wrong", event()), 403)
                self.assertEqual(post("/act", key, event()), 404)
                self.assertEqual(post(ROUTE, key, {}), 400)
                self.assertFalse(self.inbox.state()["received"])
                for _ in range(2):
                    self.assertEqual(post(ROUTE, key, event()), 200)
                lab = Lab(inbox=self.inbox)
                rows = lab.state()["ispm"]["issues"]
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["agent"], "finance")
                self.assertNotIn("private@", lab.export(html=True))
                self.assertNotIn(key, json.dumps(lab.state()))
                self.assertTrue(lab.finance_enabled)
            finally:
                server.shutdown()
                thread.join()

    def test_cross_org_and_oauth_do_not_match(self):
        payload = event()
        affected = payload["eventData"]["affectedEntity"]
        affected["sourceProductTenant"] = "elsewhere.example"
        self.inbox.accept(payload)
        self.assertEqual(self.inbox.state()["issues"], [])
        affected.update(type="AggregatedOAuthGrantAccount", additionalData={
            "clientApp": {"id": "wlp123"}, "resourceApp": {"id": "private"}})
        self.inbox.accept(payload)
        self.assertIsNone(self.inbox.state()["issues"][0]["agent"])

    def test_bounded_history(self):
        for i in range(60):
            self.inbox.accept(dict(event(), id=str(i)))
        self.assertEqual(len(self.inbox.state()["issues"]), 50)


if __name__ == "__main__":
    unittest.main()
