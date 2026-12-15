"""Offline tests for Notte credential injection and fail-closed configuration."""

import os
import tempfile
from unittest import mock

from django.test import SimpleTestCase

from availability.sources.base import SourceFetchStopped
from availability.sources.justwatch_transport import _notte_api_key


def _clear_notte_env():
    os.environ.pop("NOTTE_API_KEY", None)
    os.environ.pop("NOTTE_API_KEY_FILE", None)


class NotteTransportConfigTests(SimpleTestCase):
    def setUp(self):
        self._saved = {
            key: os.environ.get(key)
            for key in ("NOTTE_API_KEY", "NOTTE_API_KEY_FILE")
        }

    def tearDown(self):
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_missing_fails_closed(self):
        _clear_notte_env()
        with self.assertRaises(SourceFetchStopped) as ctx:
            _notte_api_key()
        self.assertIn("NOTTE_API_KEY", str(ctx.exception))

    def test_empty_fails_closed(self):
        _clear_notte_env()
        os.environ["NOTTE_API_KEY"] = "   "
        with self.assertRaises(SourceFetchStopped) as ctx:
            _notte_api_key()
        self.assertIn("NOTTE_API_KEY", str(ctx.exception))

    def test_env_is_returned(self):
        _clear_notte_env()
        os.environ["NOTTE_API_KEY"] = "test-key"
        self.assertEqual(_notte_api_key(), "test-key")

    def test_file_is_used_when_env_absent(self):
        _clear_notte_env()
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as fh:
            fh.write("test-file-key\n")
            path = fh.name
        try:
            os.environ["NOTTE_API_KEY_FILE"] = path
            self.assertEqual(_notte_api_key(), "test-file-key")
        finally:
            os.unlink(path)

    def test_env_takes_precedence(self):
        _clear_notte_env()
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as fh:
            fh.write("file-key\n")
            path = fh.name
        try:
            os.environ["NOTTE_API_KEY"] = "env-key"
            os.environ["NOTTE_API_KEY_FILE"] = path
            self.assertEqual(_notte_api_key(), "env-key")
        finally:
            os.unlink(path)

    def test_unreadable_file_fails_closed(self):
        _clear_notte_env()
        os.environ["NOTTE_API_KEY_FILE"] = "/definitely/not/a/real/notte-key"
        with self.assertRaises(SourceFetchStopped) as ctx:
            _notte_api_key()
        self.assertIn("NOTTE_API_KEY_FILE", str(ctx.exception))