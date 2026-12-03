import os
import stat
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from linkedin_auth import (
    clear_linkedin_credentials,
    ensure_linkedin_login,
    load_linkedin_credentials,
    mask_email,
    save_linkedin_credentials,
)


class LinkedInAuthTests(unittest.TestCase):
    def test_mask_email(self):
        self.assertEqual(mask_email("gabriel@gmail.com"), "g***@gmail.com")
        self.assertEqual(mask_email("a@b.co"), "a***@b.co")
        self.assertEqual(mask_email(""), "")

    def test_save_load_and_permissions_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = os.path.join(tmpdir, ".env")
            with open(env_path, "w", encoding="utf-8") as fh:
                fh.write("OTHER_KEY=keep_me\n")

            special_password = 'p@ss="w#rd"\\123!'
            with patch.dict(os.environ, {}, clear=True):
                save_linkedin_credentials("gabriel@example.com", special_password, path=env_path)
                mode = stat.S_IMODE(os.stat(env_path).st_mode)
                self.assertEqual(mode, 0o600)

                email, password = load_linkedin_credentials(env_path=env_path)
                self.assertEqual(email, "gabriel@example.com")
                self.assertEqual(password, special_password)

            with open(env_path, "r", encoding="utf-8") as fh:
                content = fh.read()
            self.assertIn("OTHER_KEY=keep_me", content)

    def test_env_vars_override_env_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = os.path.join(tmpdir, ".env")
            save_linkedin_credentials("file@example.com", "file_pass", path=env_path)

            with patch.dict(
                os.environ,
                {"LINKEDIN_EMAIL": "env@example.com", "LINKEDIN_PASSWORD": "env_pass"},
                clear=True,
            ):
                email, password = load_linkedin_credentials(env_path=env_path)
                self.assertEqual(email, "env@example.com")
                self.assertEqual(password, "env_pass")

    def test_clear_credentials_preserves_other_keys_and_deletes_if_empty(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            env_with_extra = os.path.join(tmpdir, "extra.env")
            with open(env_with_extra, "w", encoding="utf-8") as fh:
                fh.write("OTHER_KEY=stay\n")
            save_linkedin_credentials("u@example.com", "secret", path=env_with_extra)

            self.assertTrue(clear_linkedin_credentials(env_with_extra))
            with open(env_with_extra, "r", encoding="utf-8") as fh:
                content = fh.read()
            self.assertIn("OTHER_KEY=stay", content)
            self.assertNotIn("LINKEDIN_EMAIL", content)
            self.assertNotIn("LINKEDIN_PASSWORD", content)

            env_only_li = os.path.join(tmpdir, "only_li.env")
            save_linkedin_credentials("u@example.com", "secret", path=env_only_li)
            self.assertTrue(clear_linkedin_credentials(env_only_li))
            self.assertFalse(os.path.exists(env_only_li))

    @patch("linkedin_auth.time.sleep")
    def test_ensure_linkedin_login_already_logged_in(self, _mock_sleep):
        page = MagicMock()
        page.url = "https://www.linkedin.com/feed/"

        self.assertTrue(ensure_linkedin_login(page, headless=True))
        page.goto.assert_called_once_with("https://www.linkedin.com/feed/", wait_until="domcontentloaded")

    @patch("linkedin_auth.time.sleep")
    def test_ensure_linkedin_login_uses_saved_credentials(self, _mock_sleep):
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = os.path.join(tmpdir, ".env")
            save_linkedin_credentials("gabriel@example.com", "secret123", path=env_path)

            page = MagicMock()
            page.url = "https://www.linkedin.com/login"
            page.locator.return_value.count.return_value = 0

            def fake_goto(url, **_kwargs):
                if "/feed" in url:
                    page.url = "https://www.linkedin.com/login"
                else:
                    page.url = url

            def fake_click():
                page.url = "https://www.linkedin.com/feed/"

            page.goto.side_effect = fake_goto
            username_loc = MagicMock()
            password_loc = MagicMock()
            submit_loc = MagicMock()
            submit_loc.click.side_effect = fake_click
            nav_loc = MagicMock()
            nav_loc.count.return_value = 0

            def fake_locator(sel):
                if sel == "#username":
                    return username_loc
                if sel == "#password":
                    return password_loc
                if sel == "button[type='submit']":
                    return submit_loc
                return nav_loc

            page.locator.side_effect = fake_locator

            with patch.dict(os.environ, {}, clear=True):
                result = ensure_linkedin_login(page, env_path=env_path, headless=True)

            self.assertTrue(result)
            username_loc.fill.assert_called_once_with("gabriel@example.com")
            password_loc.fill.assert_called_once_with("secret123")
            submit_loc.click.assert_called_once()

    @patch("linkedin_auth.time.sleep")
    def test_ensure_linkedin_login_checkpoint_headless_returns_false(self, _mock_sleep):
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = os.path.join(tmpdir, ".env")
            save_linkedin_credentials("gabriel@example.com", "secret123", path=env_path)

            page = MagicMock()
            page.url = "https://www.linkedin.com/login"

            def fake_goto(url, **_kwargs):
                if "/feed" in url:
                    page.url = "https://www.linkedin.com/login"
                else:
                    page.url = url

            submit_loc = MagicMock()
            submit_loc.click.side_effect = lambda: setattr(
                page, "url", "https://www.linkedin.com/checkpoint/challenge/AgE..."
            )
            default_loc = MagicMock()
            default_loc.count.return_value = 0

            page.goto.side_effect = fake_goto
            page.locator.side_effect = lambda sel: submit_loc if sel == "button[type='submit']" else default_loc

            with patch.dict(os.environ, {}, clear=True):
                self.assertFalse(ensure_linkedin_login(page, env_path=env_path, headless=True))

    @patch("linkedin_auth.time.sleep")
    def test_ensure_linkedin_login_no_creds_headless_returns_false(self, _mock_sleep):
        with tempfile.TemporaryDirectory() as tmpdir:
            empty_env = os.path.join(tmpdir, "missing.env")
            page = MagicMock()
            page.url = "https://www.linkedin.com/login"
            page.locator.return_value.count.return_value = 0

            with patch.dict(os.environ, {}, clear=True):
                self.assertFalse(ensure_linkedin_login(page, env_path=empty_env, headless=True))


if __name__ == "__main__":
    unittest.main()
