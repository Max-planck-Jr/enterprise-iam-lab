"""Verify the Finance AD membership loop with ldap3's in-memory directory."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock
from xml.etree import ElementTree

from ldap3 import Connection, MOCK_SYNC, Server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from import_employee import ImportError
from provision_okta import BASELINE_OID, FINANCE_OID
from reconcile_ad_finance import GROUP, load_config, reconcile


BASE = "DC=novabank,DC=test"
PEOPLE = f"OU=People,OU=NovaBank,{BASE}"
USER = f"CN=Finance Employee,{PEOPLE}"
GROUP_DN = f"CN={GROUP},OU=Groups,OU=NovaBank,{BASE}"
KEY = "orangehrm-local:7"


class ActiveDirectoryFinanceTest(unittest.TestCase):
    def setUp(self):
        self.ad = Connection(Server("dc01.novabank.test"), client_strategy=MOCK_SYNC)
        self.ad.bind()
        self.ad.strategy.add_entry(USER, {
            "objectClass": ["top", "person", "organizationalPerson", "user"], "objectCategory": "person",
            "employeeNumber": KEY, "userAccountControl": 512,
        })
        self.ad.strategy.add_entry(GROUP_DN, {"objectClass": ["group"], "groupType": -2147483646})
        self.identity = {
            "oid": "employee-oid", "activation": {"effectiveStatus": "enabled"},
            "roleMembershipRef": [{"oid": BASELINE_OID}, {"oid": FINANCE_OID, "relation": "org:owner"}],
        }

    def run_reconciliation(self, apply=True, read=None):
        return reconcile(self.ad, BASE, KEY, read or (lambda: self.identity), apply=apply)

    def test_preview_grant_retry_and_revoke(self):
        self.assertEqual(self.run_reconciliation(), "ABSENT")
        self.identity["roleMembershipRef"].append({"oid": FINANCE_OID})
        self.assertEqual(self.run_reconciliation(apply=False), "WOULD_ADD")
        self.assertEqual(self.run_reconciliation(), "VERIFIED_ADDED")
        self.assertEqual(self.run_reconciliation(), "PRESENT")
        self.identity["roleMembershipRef"].pop()
        self.assertEqual(self.run_reconciliation(apply=False), "WOULD_REMOVE")
        self.assertEqual(self.run_reconciliation(), "VERIFIED_REMOVED")
        self.assertEqual(self.run_reconciliation(), "ABSENT")

    def test_lost_acknowledgement_rechecks_membership_and_governance(self):
        # The directory committed the change, then transport failed before verification.
        modify = self.ad.modify

        def interrupted(*args, **kwargs):
            self.assertTrue(modify(*args, **kwargs))
            raise ConnectionError("lost reply")

        self.ad.modify = Mock(side_effect=interrupted)
        self.identity["roleMembershipRef"].append({"oid": FINANCE_OID})
        with self.assertRaises(ConnectionError):
            self.run_reconciliation()
        self.assertEqual(self.run_reconciliation(apply=False), "PRESENT")
        self.assertEqual(self.run_reconciliation(), "PRESENT")
        self.ad.modify.assert_called_once()

        self.identity["roleMembershipRef"].pop()
        self.assertEqual(self.run_reconciliation(apply=False), "WOULD_REMOVE")
        with self.assertRaises(ConnectionError):
            self.run_reconciliation()
        self.assertEqual(self.run_reconciliation(), "ABSENT")
        self.assertEqual(self.ad.modify.call_count, 2)

    def test_lost_grant_before_commit_does_not_replay_after_revocation(self):
        self.ad.modify = Mock(side_effect=ConnectionError("no response"))
        self.identity["roleMembershipRef"].append({"oid": FINANCE_OID})
        with self.assertRaises(ConnectionError):
            self.run_reconciliation()
        self.identity["roleMembershipRef"].pop()
        self.assertEqual(self.run_reconciliation(), "ABSENT")
        self.ad.modify.assert_called_once()

    def test_disabled_target_cannot_receive_membership(self):
        self.identity["roleMembershipRef"].append({"oid": FINANCE_OID})
        self.ad.strategy.entries[USER]["userAccountControl"] = [b"514"]
        self.assertEqual(self.run_reconciliation(), "AD_ACCOUNT_DISABLED")

    def test_duplicate_employee_stops(self):
        self.ad.strategy.add_entry(f"CN=Duplicate,{PEOPLE}", {
            "objectClass": ["user"], "objectCategory": "person", "employeeNumber": KEY, "userAccountControl": 512,
        })
        with self.assertRaisesRegex(ImportError, "Expected one pre-staged AD user"):
            self.run_reconciliation()

    def test_revoked_during_apply_stops_before_writing(self):
        added = {**self.identity, "roleMembershipRef": [{"oid": BASELINE_OID}, {"oid": FINANCE_OID}]}
        read = Mock(side_effect=[added, self.identity])
        with self.assertRaisesRegex(ImportError, "entitlement changed"):
            self.run_reconciliation(read=read)
        self.assertEqual(self.run_reconciliation(), "ABSENT")

    def test_bind_account_scope_and_iis_default_deny(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "ad.json"
            config = json.loads((ROOT / "ad.example.json").read_text())
            target.write_text(json.dumps(config))
            self.assertEqual(load_config(target)[0], "dc01.novabank.test")
            target.write_text(json.dumps({**config, "bind_dn": f"CN=Administrator,CN=Users,{BASE}"}))
            with self.assertRaisesRegex(ImportError, "dedicated bind account"):
                load_config(target)

        xml = ElementTree.parse(ROOT / "infrastructure/iis/finance/web.config")
        rules = xml.findall("./system.webServer/security/authorization/add")
        self.assertEqual([rule.attrib for rule in rules], [
            {"accessType": "Allow", "roles": r"NOVABANK\NB-Finance-Reporting"},
            {"accessType": "Deny", "users": "*"},
        ])


if __name__ == "__main__":
    unittest.main()
