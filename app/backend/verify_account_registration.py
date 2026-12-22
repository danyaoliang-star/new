"""Regression tests for self-service account registration and family isolation."""

import unittest
from pathlib import Path
from unittest.mock import patch

from backend import verify_medical_analysis as fixture
from backend import main as health
from fastapi.testclient import TestClient


class AccountRegistrationVerification(unittest.TestCase):
    def setUp(self):
        settings = health.database_settings()
        self.assertEqual(settings.mode, "test")
        self.assertEqual(health.engine.dialect.name, "sqlite")
        self.assertEqual(
            Path(health.engine.url.database).resolve().parent,
            Path(fixture.temporary.name).resolve(),
        )
        self.client_ctx = TestClient(health.app)
        self.client = self.client_ctx.__enter__()
        self.addCleanup(lambda: self.client_ctx.__exit__(None, None, None))

    def test_register_flow_isolation_and_relogin(self):
        with patch.object(health, "consume_challenge", return_value=True):
            res = self.client.post(
                "/api/v1/accounts/register",
                json={
                    "username": "alice_2026",
                    "name": "小艾",
                    "password": "Password123",
                    "captcha_id": "test-id",
                    "captcha_code": "ABCDE",
                },
            )
        self.assertEqual(res.status_code, 201, res.text)
        self.assertEqual(res.json(), {"name": "小艾", "username": "alice_2026"})

        me = self.client.get("/api/v1/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json(), {"name": "小艾", "username": "alice_2026"})

        members = self.client.get("/api/v1/members")
        self.assertEqual(members.status_code, 200)
        rows = members.json()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "小艾")
        self.assertEqual(rows[0]["relation"], "本人")
        self.assertIn("manage", rows[0]["scopes"])

        # Strict family isolation: cannot access demo's member #1
        cross = self.client.get("/api/v1/members/1/reports")
        self.assertEqual(cross.status_code, 403)

        # Logout and login again with newly registered credentials
        out = self.client.delete("/api/v1/sessions")
        self.assertEqual(out.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/me").status_code, 401)

        with patch.object(health, "consume_challenge", return_value=True):
            relogin = self.client.post(
                "/api/v1/sessions",
                json={
                    "username": "alice_2026",
                    "password": "Password123",
                    "captcha_id": "test-id",
                    "captcha_code": "ABCDE",
                },
            )
        self.assertEqual(relogin.status_code, 200, relogin.text)
        self.assertEqual(relogin.json()["username"], "alice_2026")

    def test_duplicate_username_case_insensitive_rejected(self):
        with patch.object(health, "consume_challenge", return_value=True):
            dup_demo = self.client.post(
                "/api/v1/accounts/register",
                json={
                    "username": "DEMO",
                    "name": "冒充",
                    "password": "Password123",
                    "captcha_id": "id",
                    "captcha_code": "ABCDE",
                },
            )
        self.assertEqual(dup_demo.status_code, 409)

    def test_validation_and_captcha_errors(self):
        bad_cap = self.client.post(
            "/api/v1/accounts/register",
            json={
                "username": "valid_user",
                "name": "测试",
                "password": "Password123",
                "captcha_id": "nonexistent",
                "captcha_code": "00000",
            },
        )
        self.assertEqual(bad_cap.status_code, 400)

        with patch.object(health, "consume_challenge", return_value=True):
            weak = self.client.post(
                "/api/v1/accounts/register",
                json={
                    "username": "valid_user",
                    "name": "测试",
                    "password": "onlyletters",
                    "captcha_id": "id",
                    "captcha_code": "ABCDE",
                },
            )
            self.assertEqual(weak.status_code, 422)

            bad_user = self.client.post(
                "/api/v1/accounts/register",
                json={
                    "username": "中文 账号",
                    "name": "测试",
                    "password": "Password123",
                    "captcha_id": "id",
                    "captcha_code": "ABCDE",
                },
            )
            self.assertEqual(bad_user.status_code, 422)


if __name__ == "__main__":
    unittest.main()
