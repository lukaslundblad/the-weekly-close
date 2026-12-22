import os
import smtplib
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from email import message_from_bytes
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

from weekly_close.email_delivery import (
    EmailConfigError,
    EmailSettings,
    build_report_email,
    email_subject,
    main,
    EmailSendError,
    send_email,
    settings_from_env,
)

FULL_ENV = {
    "WEEKLY_CLOSE_SMTP_USER": "sender@example.com",
    "WEEKLY_CLOSE_SMTP_PASSWORD": "app-password",
    "WEEKLY_CLOSE_EMAIL_TO": "a@example.com, b@example.com",
}
SETTINGS = EmailSettings(user="sender@example.com", password="secret", recipients=("a@example.com",))


class SettingsTests(unittest.TestCase):
    def test_not_configured_returns_none(self):
        self.assertIsNone(settings_from_env({}))

    def test_full_configuration(self):
        settings = settings_from_env(FULL_ENV)
        self.assertEqual(settings.recipients, ("a@example.com", "b@example.com"))
        self.assertEqual((settings.host, settings.port), ("smtp.gmail.com", 465))

    def test_partial_configuration_names_the_missing_variable(self):
        env = dict(FULL_ENV, WEEKLY_CLOSE_SMTP_PASSWORD="")
        with self.assertRaisesRegex(EmailConfigError, "WEEKLY_CLOSE_SMTP_PASSWORD"):
            settings_from_env(env)

    def test_custom_host_and_port(self):
        env = dict(FULL_ENV, WEEKLY_CLOSE_SMTP_HOST="smtp.example.com", WEEKLY_CLOSE_SMTP_PORT="2465")
        settings = settings_from_env(env)
        self.assertEqual((settings.host, settings.port), ("smtp.example.com", 2465))

    def test_bad_port_is_reported(self):
        with self.assertRaises(EmailConfigError):
            settings_from_env(dict(FULL_ENV, WEEKLY_CLOSE_SMTP_PORT="ssl"))

    def test_repr_hides_the_password(self):
        self.assertNotIn("secret", repr(SETTINGS))


class MessageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        (self.folder / "graphs").mkdir()
        (self.folder / "graphs" / "ABC_last_6d.png").write_bytes(b"\x89PNG fake")
        self.report = self.folder / "weekly_close_2026-12-04_08-00-00.md"
        self.report.write_text(
            "# Report\n\n![ABC chart](graphs/ABC_last_6d.png)\n![ABC again](graphs/ABC_last_6d.png)\n"
            "![missing](graphs/none.png)\nÅsa Bergman\n",
            encoding="utf-8",
        )

    def test_subject_has_the_iso_week(self):
        self.assertEqual(email_subject(self.report), "The Weekly Close, week 49 (2026-12-04)")
        self.assertEqual(email_subject(Path("report.md")), "The Weekly Close")

    def test_message_body_and_attachments(self):
        message = build_report_email(self.report, SETTINGS)
        self.assertEqual(message["To"], "a@example.com")
        body = message.get_body(preferencelist=("plain",)).get_content()
        self.assertIn("[Chart attached: ABC chart]", body)
        self.assertIn("Åsa Bergman", body)
        self.assertNotIn("](graphs/", body)
        names = [part.get_filename() for part in message.iter_attachments()]
        # The report itself, and each existing chart once.
        self.assertEqual(names, [self.report.name, "ABC_last_6d.png"])

    def test_message_survives_a_round_trip(self):
        parsed = message_from_bytes(bytes(build_report_email(self.report, SETTINGS)))
        self.assertTrue(parsed.is_multipart())
        self.assertIn("week 49", parsed["Subject"])


class SendTests(unittest.TestCase):
    def test_send_logs_in_and_sends(self):
        smtp = MagicMock()
        factory = MagicMock()
        factory.return_value.__enter__.return_value = smtp
        message = MagicMock()
        send_email(message, SETTINGS, smtp_factory=factory)
        self.assertEqual(factory.call_args.args, ("smtp.gmail.com", 465))
        smtp.login.assert_called_once_with("sender@example.com", "secret")
        smtp.send_message.assert_called_once_with(message)

    def test_failed_login_names_the_step(self):
        smtp = MagicMock()
        smtp.login.side_effect = smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
        factory = MagicMock()
        factory.return_value.__enter__.return_value = smtp
        with self.assertRaises(EmailSendError) as caught:
            send_email(MagicMock(), SETTINGS, smtp_factory=factory)
        text = str(caught.exception)
        self.assertIn("logging in to smtp.gmail.com", text)
        self.assertIn("SMTPServerDisconnected: Connection unexpectedly closed", text)
        self.assertIn("app password", text)
        smtp.send_message.assert_not_called()

    def test_failed_connection_names_the_step(self):
        factory = MagicMock(side_effect=OSError("Network is unreachable"))
        with self.assertRaises(EmailSendError) as caught:
            send_email(MagicMock(), SETTINGS, smtp_factory=factory)
        self.assertIn("connecting to smtp.gmail.com:465", str(caught.exception))
        self.assertNotIn("app password", str(caught.exception))

    def test_failed_send_names_the_step(self):
        smtp = MagicMock()
        smtp.send_message.side_effect = smtplib.SMTPDataError(552, b"Message too large")
        factory = MagicMock()
        factory.return_value.__enter__.return_value = smtp
        with self.assertRaises(EmailSendError) as caught:
            send_email(MagicMock(), SETTINGS, smtp_factory=factory)
        self.assertIn("sending the message", str(caught.exception))


class MainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.report = Path(self.tmp.name) / "weekly_close_2026-12-04_08-00-00.md"
        self.report.write_text("# Report\n", encoding="utf-8")

    def run_main(self, argv, env):
        out, err = StringIO(), StringIO()
        with patch.dict(os.environ, env, clear=True), redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_dry_run_writes_an_eml_file_without_settings(self):
        code, out, _ = self.run_main([str(self.report), "--dry-run"], {})
        self.assertEqual(code, 0)
        self.assertTrue(self.report.with_suffix(".eml").exists())
        self.assertIn(".eml", out)

    def test_sending_without_settings_fails_clearly(self):
        code, _, err = self.run_main([str(self.report)], {})
        self.assertEqual(code, 1)
        self.assertIn("not configured", err)

    def test_send_uses_the_settings(self):
        with patch("weekly_close.email_delivery.send_email") as send:
            code, out, _ = self.run_main([str(self.report)], FULL_ENV)
        self.assertEqual(code, 0)
        self.assertEqual(send.call_args.args[1].user, "sender@example.com")
        self.assertIn("a@example.com, b@example.com", out)

    def test_missing_report(self):
        code, _, err = self.run_main([str(self.report.with_name("nope.md"))], FULL_ENV)
        self.assertEqual(code, 1)
        self.assertIn("No report", err)


if __name__ == "__main__":
    unittest.main()
