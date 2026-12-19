import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import dns.exception
import dns.resolver
from fastapi import HTTPException

from app.core.institution_ownership import create_ownership_challenge, verify_ownership_challenge
from app.core.security import create_access_token


class InstitutionOwnershipTest(unittest.TestCase):
    def setUp(self):
        self.contact = "office@alpha.edu"
        self.admin = "admin@alpha.edu"
        self.proof = create_ownership_challenge(self.contact, self.admin)

    def verify(self, token=None):
        verify_ownership_challenge(self.contact, self.admin, token or self.proof["challenge"])

    def test_exact_dns_record_can_be_split_into_txt_strings(self):
        expected = self.proof["record_value"].encode("ascii")
        with patch("app.core.institution_ownership.dns.resolver.resolve", return_value=[
            SimpleNamespace(strings=(b"an unrelated TXT record",)),
            SimpleNamespace(strings=(expected[:25], expected[25:])),
        ]) as lookup:
            self.verify()
        lookup.assert_called_once_with("_ekeekrta-verification.alpha.edu.", "TXT", lifetime=4, search=False)

    def test_wrong_dns_record_and_missing_dns_deny_registration(self):
        other = create_ownership_challenge(self.contact, self.admin)
        other_answer = SimpleNamespace(strings=(other["record_value"].encode("ascii"),))
        with patch("app.core.institution_ownership.dns.resolver.resolve", return_value=[other_answer]):
            with self.assertRaisesRegex(HTTPException, "not visible"):
                self.verify()
        with patch("app.core.institution_ownership.dns.resolver.resolve", side_effect=dns.resolver.NXDOMAIN):
            with self.assertRaisesRegex(HTTPException, "not visible"):
                self.verify()
        with patch("app.core.institution_ownership.dns.resolver.resolve", side_effect=dns.exception.Timeout):
            with self.assertRaises(HTTPException) as error:
                self.verify()
            self.assertEqual(error.exception.status_code, 503)

    def test_tokens_are_bound_to_the_requested_emails_and_purpose(self):
        with patch("app.core.institution_ownership.dns.resolver.resolve") as lookup:
            with self.assertRaisesRegex(HTTPException, "does not match"):
                verify_ownership_challenge(self.contact, "other@alpha.edu", self.proof["challenge"])
            with self.assertRaisesRegex(HTTPException, "does not match"):
                self.verify(create_access_token({"sub": "123"}))
            with self.assertRaisesRegex(HTTPException, "invalid or expired"):
                self.verify(create_access_token({"sub": "123"}, expires_delta=-timedelta(hours=1)))
            lookup.assert_not_called()
