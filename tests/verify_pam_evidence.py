"""Reject partial audit records and ensure the client report carries no secrets."""
import json
from pathlib import Path
import sys
import unittest
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pam_evidence import evidence, presentation


class CredentialEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.lines = []
        for operation, target, version in (("create", "ops01", 1), ("update", "ops01", 2),
                                           ("create", "outside", None)):
            record = {
                "auth": {"policies": ["settlement-writer"], "client_token": "private-token"},
                "time": "2026-01-02T10:00:00Z",
                "request": {"id": str(uuid4()), "path": "training/data/" + target,
                            "operation": operation, "data": {"credential": "private-secret"}},
            }
            self.lines.append(json.dumps(dict(record, type="request")))
            self.lines.append(json.dumps(dict(record, type="response",
                                              error=None if version else "permission denied",
                                              response={"data": {"version": version}})))

    def test_sanitized_outputs_and_optional_rule_status(self):
        events = evidence(self.lines)
        self.assertNotIn("private-", json.dumps(events) + presentation(events, True))
        self.assertEqual(presentation(events, True).count("100511"), 2)
        self.assertEqual(presentation(events, True).count("100512"), 1)
        self.assertEqual(presentation(events, False).count("Not run"), 3)

    def test_incomplete_duplicate_or_unexpected_results_are_rejected(self):
        for lines in (self.lines[:-1], self.lines[1:], self.lines + self.lines,
                      [line.replace("permission denied", "unavailable") for line in self.lines],
                      [line.replace("ops01", "unexpected") for line in self.lines]):
            with self.assertRaises(ValueError):
                evidence(lines)


if __name__ == "__main__":
    unittest.main()
