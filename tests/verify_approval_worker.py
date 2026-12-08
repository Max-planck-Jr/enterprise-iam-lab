"""Verify the approval-to-Okta handoff with simulated API responses."""

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
from threading import Thread
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from approval_worker import INELIGIBLE, VERIFIED, WAITING, reconcile, status_handler
from finance_requests import FINANCE_OID
from import_employee import ImportError
from provision_okta import BASELINE_GROUP, BASELINE_OID, FINANCE_GROUP


KEY = "orangehrm-local:7"
API = "https://demo.okta.example/api/v1"


class ApprovalWorkerTest(unittest.TestCase):
    def setUp(self):
        self.person = {
            "oid": "employee-oid",
            "givenName": "Avery",
            "familyName": "Example",
            "emailAddress": "avery@example.test",
            "activation": {"effectiveStatus": "enabled"},
            "roleMembershipRef": [{"oid": BASELINE_OID}],
        }
        self.status = "ACTIVE"
        self.memberships = {"baseline"}
        self.apply_write = True
        self.request = Mock(side_effect=self.okta)
        self.connect = Mock(return_value=(API, "Bearer fixture", self.request))
        self.read = Mock(return_value=self.person)

    def okta(self, method, url, **kwargs):
        path = url.removeprefix(API)
        if method == "GET":
            if path in {"/groups/baseline", "/groups/finance"}:
                name = BASELINE_GROUP if path.endswith("baseline") else FINANCE_GROUP
                return {"type": "OKTA_GROUP", "profile": {"name": name}}
            if path.startswith("/users?"):
                return [{"id": "okta-user"}]
            if path == "/users/okta-user":
                return {"id": "okta-user", "status": self.status, "profile": {
                    "employeeNumber": KEY, "login": self.person["emailAddress"],
                }}
            if path == "/users/okta-user/groups":
                return [{"id": group} for group in self.memberships]
        if method == "PUT" and path == "/groups/finance/users/okta-user":
            self.assertEqual(kwargs["expected"], (204,))
            if self.apply_write:
                self.memberships.add("finance")
            return None
        self.fail(f"Unexpected Okta request {method} {path}")

    def check(self):
        return reconcile(KEY, self.read, self.connect, "baseline", "finance")

    def writes(self):
        return [entry for entry in self.request.call_args_list if entry.args[0] != "GET"]

    def grant(self):
        self.person["roleMembershipRef"].append({"oid": FINANCE_OID, "relation": "org:default"})

    def test_waits_until_member_assignment_and_verifies_exactly_one_write(self):
        self.person["roleMembershipRef"].append({"oid": FINANCE_OID, "relation": "org:owner"})
        self.assertEqual(self.check(), WAITING)
        self.connect.assert_not_called()
        self.grant()
        self.assertEqual(self.check(), VERIFIED)
        self.assertEqual(self.memberships, {"baseline", "finance"})
        self.assertEqual(self.check(), VERIFIED)
        self.assertEqual(len(self.writes()), 1)

    def test_identity_role_removed_during_check(self):
        self.grant()
        self.read.side_effect = [self.person, {**self.person, "roleMembershipRef": [{"oid": BASELINE_OID}]}]
        self.assertEqual(self.check(), WAITING)
        self.assertEqual(self.writes(), [])

    def test_disabled_identity(self):
        self.grant()
        self.person["activation"]["effectiveStatus"] = "disabled"
        self.assertEqual(self.check(), INELIGIBLE)
        self.connect.assert_not_called()

    def test_staged_account_and_missing_baseline(self):
        self.grant()
        self.status = "STAGED"
        with self.assertRaisesRegex(ImportError, "active Okta"):
            self.check()
        self.status = "ACTIVE"
        self.memberships.clear()
        with self.assertRaisesRegex(ImportError, "Workforce Baseline"):
            self.check()
        self.assertEqual(self.writes(), [])

    def test_acknowledged_but_unconfirmed_grant(self):
        self.grant()
        self.apply_write = False
        with self.assertRaisesRegex(ImportError, "yet to confirm"):
            self.check()
        self.assertEqual(len(self.writes()), 1)
        self.apply_write = True
        self.assertEqual(self.check(), VERIFIED)

    def test_browser_status(self):
        status = (WAITING, "Waiting time")
        with ThreadingHTTPServer(("127.0.0.1", 0), status_handler(KEY, lambda: status)) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                connection.request("GET", "/")
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                page = response.read().decode()
                self.assertIn(WAITING, page)
                self.assertIn('http-equiv="refresh"', page)
                status = (VERIFIED, "Verification time")
                connection.request("GET", "/")
                response = connection.getresponse()
                page = response.read().decode()
                self.assertIn(VERIFIED, page)
                self.assertNotIn('http-equiv="refresh"', page)
                connection.request("GET", "/", headers={"Host": "unexpected.example"})
                self.assertEqual(connection.getresponse().status, 400)
            finally:
                connection.close()
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
