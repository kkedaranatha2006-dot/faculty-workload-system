import os
import unittest
from unittest.mock import patch

import mysql.connector
from werkzeug.security import check_password_hash

import app as app_module


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.result = None

    def execute(self, query, params=()):
        query = " ".join(query.split())
        if query.startswith("SELECT id FROM users"):
            self.result = {"id": 1}
        elif query.startswith("SELECT created_at"):
            self.result = None
        elif query.startswith("INSERT INTO password_reset_codes"):
            self.connection.reset = {
                "code_hash": params[1],
                "attempts": 0,
                "is_valid": True,
            }
        elif query.startswith("SELECT code_hash, attempts"):
            self.result = self.connection.reset
        elif query.startswith("UPDATE users SET password_hash"):
            self.connection.password_hash = params[0]
        elif query.startswith("UPDATE password_reset_codes SET code_hash=NULL"):
            self.connection.reset["code_hash"] = None
        else:
            raise AssertionError("Unexpected SQL query: " + query)

    def fetchone(self):
        return self.result

    def close(self):
        pass


class FakeConnection:
    def __init__(self):
        self.reset = None
        self.password_hash = None
        self.commits = 0
        self.rollbacks = 0

    def cursor(self, dictionary=False):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass


class AppSmokeTests(unittest.TestCase):
    def setUp(self):
        app_module.app.config.update(TESTING=True)
        self.client = app_module.app.test_client()

    def test_public_pages_and_static_assets_load_without_vercel_login(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/forgot-password").status_code, 200)
        response = self.client.get("/css/style.css")
        try:
            self.assertEqual(response.status_code, 200)
        finally:
            response.close()

    def test_protected_page_uses_application_login(self):
        response = self.client.get("/dashboard")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")

    def test_missing_smtp_configuration_is_explained_without_database_access(self):
        with patch.dict(os.environ, {}, clear=True), \
                patch.object(app_module, "smtp_is_configured", return_value=False), \
                patch.object(app_module, "get_db") as get_db:
            response = self.client.post(
                "/forgot-password",
                data={"step": "send", "email": "sample@example.com"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"SMTP_HOST", response.data)
        get_db.assert_not_called()

    def test_database_connection_failure_returns_helpful_service_error(self):
        with patch.object(
            app_module,
            "get_db",
            side_effect=mysql.connector.Error("sample database outage"),
        ):
            response = self.client.post(
                "/",
                data={"username": "sample", "password": "sample", "role": "HOD"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertIn(b"could not reach its database", response.data)
        self.assertNotIn(b"sample database outage", response.data)

    def test_reset_code_can_be_sent_and_used_with_sample_database(self):
        connection = FakeConnection()
        sent_codes = []

        with patch.object(app_module, "get_db", return_value=connection), \
                patch.object(app_module, "smtp_is_configured", return_value=True), \
                patch.object(
                    app_module,
                    "send_password_reset_code",
                    side_effect=lambda email, code: sent_codes.append((email, code)),
                ):
            send_response = self.client.post(
                "/forgot-password",
                data={"step": "send", "email": "sample@example.com"},
            )

            self.assertEqual(send_response.status_code, 200)
            self.assertIn(b"Six-digit code", send_response.data)
            self.assertEqual(len(sent_codes), 1)
            self.assertEqual(sent_codes[0][0], "sample@example.com")
            self.assertTrue(
                check_password_hash(connection.reset["code_hash"], sent_codes[0][1])
            )

            reset_response = self.client.post(
                "/forgot-password",
                data={
                    "step": "reset",
                    "email": "sample@example.com",
                    "code": sent_codes[0][1],
                    "password": "new-sample-password",
                    "confirm_password": "new-sample-password",
                },
                follow_redirects=True,
            )

        self.assertEqual(reset_response.status_code, 200)
        self.assertIn(b"Password changed. You can now log in.", reset_response.data)
        self.assertTrue(
            check_password_hash(connection.password_hash, "new-sample-password")
        )
        self.assertIsNone(connection.reset["code_hash"])

    def test_gmail_smtp_configuration_sends_through_tls(self):
        settings = {
            "SMTP_HOST": "smtp.gmail.com",
            "SMTP_USERNAME": "sample@gmail.com",
            "SMTP_PASSWORD": "sample-app-password",
            "SMTP_FROM": "sample@gmail.com",
        }
        with patch.dict(os.environ, settings, clear=True), \
                patch.object(app_module.smtplib, "SMTP") as smtp_factory, \
                patch.object(
                    app_module.ssl,
                    "create_default_context",
                    return_value=object(),
                ) as create_context:
            app_module.send_password_reset_code("recipient@example.com", "123456")

        smtp_factory.assert_called_once_with("smtp.gmail.com", 587, timeout=15)
        smtp = smtp_factory.return_value.__enter__.return_value
        smtp.starttls.assert_called_once_with(context=create_context.return_value)
        smtp.login.assert_called_once_with("sample@gmail.com", "sample-app-password")
        smtp.send_message.assert_called_once()


if __name__ == "__main__":
    unittest.main()
