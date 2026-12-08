"""Verify the NovaBank group comparison and roster pagination."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import Thread
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from import_employee import ImportError, call
from provision_okta import BASELINE_GROUP, BASELINE_OID, FINANCE_GROUP, FINANCE_OID
from reconcile_okta import compare, group_members, midpoint_people, render_report


def person(number, *roles, status="enabled"):
    return {
        "oid": f"oid{number}", "employeeNumber": f"orangehrm-local:{number}",
        "emailAddress": f"employee{number}@example.test",
        "activation": {"effectiveStatus": status},
        "roleMembershipRef": [{"oid": role, "relation": relation} for role, relation in roles],
    }


def profile(number, login=None):
    return {"employeeNumber": f"orangehrm-local:{number}", "login": login or f"employee{number}@example.test"}


def page(*people):
    return {"object": {"@type": "c:ObjectListType", "object": list(people)}}


class ReconciliationTest(unittest.TestCase):
    def test_midpoint_paging_and_duplicate_keys(self):
        first = person(1)
        duplicate = {**first, "oid": "other"}
        read = Mock(side_effect=[page(first), page(duplicate), page()])
        self.assertEqual(midpoint_people("http://midpoint/users", "Basic fixture", request=read, page_size=1),
                         {"orangehrm-local:1": [first, duplicate]})
        self.assertEqual([c.kwargs["payload"]["query"]["paging"]["offset"] for c in read.call_args_list], [0, 1, 2])

    def test_midpoint_repeated_page_stops(self):
        read = Mock(return_value=page(person(1)))
        with self.assertRaisesRegex(ImportError, "paging repeated"):
            midpoint_people("http://midpoint/users", "Basic fixture", request=read, page_size=1)

    def test_compare_matches_and_drift(self):
        baseline = (BASELINE_OID, "org:default")
        finance = (FINANCE_OID, "org:default")
        owner = (FINANCE_OID, "org:owner")
        people = {p["employeeNumber"]: [p] for p in [
            person(1, baseline, finance), person(2, baseline, owner), person(3, baseline, finance, status="disabled"),
            person(4, baseline), person(5, baseline), person(6, status="unknown"), person(7, baseline),
            person(8, baseline), person(9, baseline, finance),
        ]}
        people["orangehrm-local:8"].append({**person(8, baseline), "oid": "duplicate"})
        rosters = {
            BASELINE_GROUP: {
                "okta1": profile(1, "Employee1@EXAMPLE.TEST"), "okta2": profile(2), "okta3": profile(3),
                "okta5": profile(5, "unrelated@example.test"), "okta7a": profile(7), "okta9": profile(9),
            },
            FINANCE_GROUP: {
                "okta1": profile(1), "okta2": profile(2), "okta7b": profile(7),
                "unknown": profile(88), "unmanaged": {"login": "outside@example.test"},
            },
        }
        matches, findings = compare(people, rosters)
        self.assertEqual(matches, 1)
        self.assertEqual({(label, identity) for label, identity, _ in findings}, {
            ("Unexpected membership", "orangehrm-local:2"), ("Unexpected membership", "orangehrm-local:3"),
            ("Missing membership", "orangehrm-local:4"), ("Login mismatch", "orangehrm-local:5"),
            ("Unknown midPoint status", "orangehrm-local:6"), ("Ambiguous identity", "orangehrm-local:7"),
            ("Ambiguous identity", "orangehrm-local:8"), ("Missing membership", "orangehrm-local:9"),
            ("Unlinked Okta member", "unknown"), ("Unlinked Okta member", "unmanaged"),
        })
        report = render_report(people, matches, findings)
        self.assertIn("Unexpected membership", report)
        self.assertNotIn("@example.test", report)

    def test_okta_pagination_combines_link_headers_and_keeps_dpop_nonce(self):
        from okta_token import DPoP

        class Fixture(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                entry = 1 if self.path.endswith("limit=200") else 2
                body = json.dumps([{"id": f"okta{entry}", "profile": profile(entry)}]).encode()
                self.send_response(200)
                if entry == 1:
                    base = f"http://127.0.0.1:{self.server.server_port}/api/v1/groups/baseline/users"
                    self.send_header("Link", f'<{base}?after=okta1>; rel="next"')
                    self.send_header("Link", f'<{base}?limit=200>; rel="self"')
                self.send_header("DPoP-Nonce", "fixture-nonce")
                self.end_headers()
                self.wfile.write(body)

        with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            api = f"http://127.0.0.1:{server.server_port}/api/v1"
            try:
                self.assertEqual(set(group_members(api, "Bearer fixture", "baseline", call)), {"okta1", "okta2"})
                # Proof signing is tested separately. The adapter must preserve pagination headers.
                with patch.object(DPoP, "__init__", return_value=None), patch.object(DPoP, "headers", return_value={}):
                    proof = DPoP()
                    proof.api_nonce = None
                    self.assertEqual(set(group_members(api, "DPoP fixture", "baseline", proof.call)), {"okta1", "okta2"})
                    self.assertEqual(proof.api_nonce, "fixture-nonce")
            finally:
                server.shutdown()
                thread.join()

    def test_okta_rejects_foreign_continuation_before_sending_token(self):
        def read(*args, response_headers, **kwargs):
            response_headers["Link"] = '<https://other.example/api/v1/groups/baseline/users?after=abc>; rel="next"'
            return []

        request = Mock(side_effect=read)
        with self.assertRaisesRegex(ImportError, "outside"):
            group_members("https://org.example/api/v1", "Bearer fixture", "baseline", request)
        request.assert_called_once()


if __name__ == "__main__":
    unittest.main()
