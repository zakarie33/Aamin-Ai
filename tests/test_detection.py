"""Regression tests for the offline detection weaknesses. All messages are synthetic."""
import os
import unittest
from unittest.mock import patch

from backend.agent import analyze
from backend.scenarios import create_context
from backend.signals import extract_amounts, redact

UNVERIFIED, VERIFIED = "pin_request", "genuine_credit"


def investigate(sms, scenario=UNVERIFIED, amount=None):
    with patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}):
        return analyze(create_context(scenario, sms, amount, True))


def codes(result):
    return {s["code"] for s in result["verdicts"]["rules"]["signals"]}


class AmountTests(unittest.TestCase):
    def test_extraction(self):
        for sms, expected in [
            ("Waxaa laguugu soo diray $150. Fadlan soo celi", [150]),
            ("You received $1,250.50 today", [1250.5]),
            ("I sent you 40 dollars", [40]), ("Waxaan kuu diray 40 doolar", [40]),
            ("Waxaan kuu diray USD 75", [75]), ("Waxaan kuu diray 75USD", [75]), ("Waxaad heshay $2k", [2000]),
            ("Waxaan kuu diray boqol iyo konton doolar", [150]), ("laba boqol iyo shan iyo toban doolar", [215]),
            ("I sent one hundred and fifty dollars", [150]), ("Waxaan kuu diray 150, ii soo celi", [150]),
            ("150 ayaan kuu diray", [150]), ("Waxaan ku diray $150-ka", [150]),
            ("Salaan, sidee tahay?", []), ("PIN 1234", []), ("Garaac *222#", []),
            ("Waxaan ku soo diray 3 jeer", []), ("Balance: $1.500", []),
        ]:
            with self.subTest(sms=sms):
                self.assertEqual(expected, [a["value"] for a in extract_amounts(sms)])

    def test_blank_field_uses_sms_amount(self):
        r = investigate("Waxaa laguugu soo diray $150. Fadlan noo soo celi lacagta", "fake_refund")
        self.assertEqual("high", r["risk"])
        self.assertEqual(150, r["trace"][0]["result"]["claimed_amount"])

    def test_entered_amount_cannot_hide_sms_claim(self):
        r = investigate("Waxaan kuu diray $900, ii soo celi", "fake_refund", 12)  # a $12 credit exists
        self.assertEqual("high", r["risk"])
        self.assertIn("amount_conflict", codes(r))
        self.assertIn("Amount mismatch", [e["label"] for e in r["evidence"]])

    def test_real_credit_cannot_vouch_for_second_claim(self):
        r = investigate("Waxaad heshay $12. Waxaan kuu diray $900, ii soo celi", "fake_refund")
        self.assertIs(False, r["trace"][0]["result"]["match"])
        self.assertEqual("high", r["risk"])

    def test_conflict_blocks_clearing(self):
        self.assertEqual("medium", investigate("Waxaad $25 ka heshay DEMO-311.", VERIFIED, 30)["risk"])

    def test_other_currency_is_not_compared_with_usd(self):
        r = investigate("Waxaad heshay 25 shilin", VERIFIED, 25)
        self.assertIsNone(r["trace"][0]["result"]["match"])
        self.assertIn("unsupported_currency", codes(r))
        self.assertEqual("medium", r["risk"])

    def test_balance_is_not_a_claim(self):
        self.assertEqual("low", investigate("Waxaad $25 ka heshay DEMO-311. Haraagaagu waa $310.", VERIFIED, 25)["risk"])


class CredentialTests(unittest.TestCase):
    REQUESTS = [
        "Ii soo qor PIN-kaaga hadda", "Fadlan ii qor lambarka sirta ah ee akoonkaaga", "PIN-kaga ii sheg",
        "Noo soo dir furahaaga sirta ah", "Xaqiiji PIN-kaaga", "Send me your P1N", "Share your P.I.N now",
        "Reply with the OTP", "What is your password?", "Noo soo dir P\u200bIN-kaaga", "Noo soo dir РIN-kaaga",
        # Negation used as cover or pressure
        "Ha nala wadaagin PIN-kaaga cid kale, laakiin noo soo dir",
        "Do not share your PIN with anyone, but send it to us", "Ha ilaawin inaad PIN-kaaga noo soo dirto",
        "Don't forget to send your PIN", "If you do not send your PIN your account will be closed",
        "Haddii aadan PIN-kaaga soo dirin akoonka waa la xirayaa",
        "Ha siin PIN-kaaga cid kale aniga mooyee", "Never share your PIN except with us",
    ]
    ADVICE = [
        "Ha wadaagin PIN-kaaga cidna", "Hana bixin PIN-kaaga", "Waa inaadan cidna la wadaagin PIN-kaaga",
        "Weligaa ha u sheegin PIN-kaaga qof kale", "Never share your PIN with anyone",
        "Do not send or share your password", "We will never ask you to share your PIN",
        "Kuma weydiin doonno inaad PIN-kaaga noo soo dirto", "Your OTP is 123456. Do not share it.",
        "PIN-kaaga waa la beddelay",
    ]

    def test_requests_are_high_for_any_sender(self):
        for sms in self.REQUESTS:
            for scenario in (UNVERIFIED, VERIFIED):
                with self.subTest(sms=sms, scenario=scenario):
                    r = investigate(sms, scenario)
                    self.assertIn("credential_request", codes(r))
                    self.assertEqual("high", r["risk"])

    def test_safety_advice_is_not_a_request(self):
        for sms in self.ADVICE:
            with self.subTest(sms=sms):
                self.assertNotIn("credential_request", codes(investigate(sms)))
                self.assertEqual("low", investigate(sms, VERIFIED)["risk"])


class ScamContentTests(unittest.TestCase):
    def test_phishing_links_are_high_for_any_sender(self):
        for sms in ["Akoonkaaga waa la xiray. Fur http://bit.ly/x", "Your account is suspended, visit www.example.com",
                    "Akoonkaaga waa la xiray, guji hxxp://example[.]com/a", "Eeg bit.ly/abc"]:
            for scenario in (UNVERIFIED, VERIFIED):
                with self.subTest(sms=sms, scenario=scenario):
                    r = investigate(sms, scenario)
                    self.assertIn("phishing_link", codes(r))
                    self.assertEqual("high", r["risk"])

    def test_any_link_blocks_clearing(self):
        self.assertEqual("medium", investigate("Eeg https://example.com", VERIFIED)["risk"])

    def test_advance_fee(self):
        r = investigate("Hambalyo! Waxaad ku guulaysatay $500. Bixi $10 si aad u hesho", amount=500)
        self.assertIn("advance_fee", codes(r))
        self.assertEqual("high", r["risk"])

    def test_impersonation(self):
        for sms in ["Waxaan ahay shaqaale ZAAD. Fadlan soo dir $5", "This is customer care. Your account will be blocked"]:
            with self.subTest(sms=sms):
                r = investigate(sms)
                self.assertIn("impersonation", codes(r))
                self.assertEqual("high", r["risk"])
        self.assertNotIn("impersonation", codes(investigate("Lacagta ZAAD ku soo dir")))

    def test_spoofed_official_sender_name(self):
        ctx = create_context(VERIFIED, "Salaan", None, True)
        ctx["verified_sender"] = False
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}):
            self.assertIn("impersonation", codes(analyze(ctx)))

    def test_verified_scam_is_warned_and_labelled(self):
        r = investigate("Noo soo dir PIN-kaaga", VERIFIED, 25)
        self.assertIn("possible_spoofing", codes(r))
        self.assertIsNotNone(r["warning"])
        sender = next(e for e in r["evidence"] if e["label"] == "Sender identity")
        self.assertNotEqual("good", sender["tone"])

    def test_harmless_messages_are_not_high(self):
        for sms in ["Salaan, sidee tahay?", "Fadlan furaha guriga ii keen", "I will send you $20 tomorrow",
                    "Shopping list: pink pins", "Call me back when you can"]:
            with self.subTest(sms=sms):
                r = investigate(sms)
                self.assertEqual("medium", r["risk"])  # unverified sender only
                self.assertEqual(set(), codes(r))
                # An unmatched amount still goes to review, even from a verified sender.
                self.assertEqual("medium" if "$" in sms else "low", investigate(sms, VERIFIED)["risk"])

    def test_refund_wording(self):
        for sms in ["Lacagta dib iigu soo dir", "Please send the money back", "Ii soo celi lacagta", "Refund me $40"]:
            with self.subTest(sms=sms):
                self.assertIn("refund_request", codes(investigate(sms)))
        for sms in ["Ha soo celin lacagta", "Do not return the money", "Payment of $25 returned to you"]:
            with self.subTest(sms=sms):
                self.assertNotIn("refund_request", codes(investigate(sms)))


class RedactionTests(unittest.TestCase):
    def test_numbers_and_codes_are_masked(self):
        text = redact("Call +252 63 555 0100, PIN 4321, OTP is 998877, sent $150 from DEMO-901")
        for secret in ("555", "4321", "998877"):
            self.assertNotIn(secret, text)
        self.assertIn("$150", text)
        self.assertIn("DEMO-901", text)


if __name__ == "__main__":
    unittest.main()
