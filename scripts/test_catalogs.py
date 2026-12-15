"""Offline regression tests for the rendered Pages site."""

import io
import os
import subprocess
import tempfile
import unittest
import urllib.error
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import catalogs


class CatalogSiteTests(unittest.TestCase):
    def build(self, *, fetch=True, response=None, validation=None):
        data = {"entries": [{
            "identifier": catalogs.ID_BASE + "sample",
            "displayName": "Sample",
            "description": "Sample catalog",
            "url": "https://example.org/catalog",
            "type": catalogs.CATALOG_TYPE,
        }]}
        text = catalogs.canonical(data)
        valid = {"valid": True}
        response = response or (b'{"entries":[{}]}', "application/json")
        env = {"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "sample/repo", "GITHUB_RUN_ID": "789"}
        with (
            tempfile.TemporaryDirectory() as out,
            patch.dict(os.environ, env, clear=True),
            patch.object(catalogs, "find_cli", return_value="ai-catalog"),
            patch.object(catalogs, "validator_version", return_value="v0.2.2") as version,
            patch.object(catalogs, "read_catalog_text", return_value=text),
            patch.object(catalogs, "run_validator", side_effect=[valid, validation or valid]),
            patch.object(catalogs, "fetch", side_effect=[response]) as get,
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(catalogs.cmd_build(Namespace(fetch=fetch, out=out)), 0)
            self.assertEqual(get.call_count, int(fetch))
            self.assertEqual(version.call_count, int(fetch))
            self.assertEqual((Path(out) / "ai-catalog.json").read_text(), text)
            return (Path(out) / "index.html").read_text()

    def test_records_utc_and_source(self):
        page = self.build()
        self.assertIn('data-status="passed"', page)
        self.assertIn('/sample/repo/actions/runs/789', page)
        self.assertRegex(page, r'Checked <time datetime="[0-9T:-]+Z">[^<]+ UTC</time>')
        self.assertIn('Passed (1)', page)
        self.assertIn('Validator · ai-catalog v0.2.2', page)

    def test_reads_version_from_configured_cli(self):
        with patch.object(catalogs.subprocess, "run") as run:
            for output, expected in [
                ("ai-catalog 0.2.2\n", "v0.2.2"),
                ("ai-catalog v0.10.0", "v0.10.0"),
                ("<untrusted>", "version unavailable"),
            ]:
                run.return_value.stdout = output
                self.assertEqual(catalogs.validator_version("local-cli"), expected)
                self.assertEqual(run.call_args.args[0], ["local-cli", "version"])
            run.side_effect = subprocess.TimeoutExpired("local-cli", 5)
            self.assertEqual(catalogs.validator_version("local-cli"), "version unavailable")

    def test_no_fetch_is_never_green(self):
        page = self.build(fetch=False)
        self.assertIn('data-status="unchecked"', page)
        self.assertNotIn('<time', page)
        self.assertNotIn('Validator ·', page)
        self.assertNotIn('data-status="passed"', page)

    def test_warning_is_visible_and_escaped(self):
        page = self.build(validation={"valid": True, "warnings": ["<b>issue</b>"]})
        self.assertIn('data-status="warning"', page)
        self.assertIn('&lt;b&gt;issue&lt;/b&gt;', page)
        self.assertNotIn('<b>issue</b>', page)

    def test_failures_still_publish(self):
        for response, report, state, detail in [
            (urllib.error.HTTPError("url", 503, "failed", {}, None), None, "unavailable", "HTTP 503"),
            (OSError("/tmp/private"), None, "unavailable", "Could not retrieve"),
            (None, subprocess.TimeoutExpired("cli", 120), "unavailable", "Validator timed out"),
            ((b"invalid", "text/html"), None, "error", "did not return JSON"),
            ((b'{"entries":[]}', "application/json"), None, "error", "has no entries"),
            (None, {"valid": False}, "error", "did not confirm"),
        ]:
            with self.subTest(detail=detail):
                page = self.build(response=response, validation=report)
                self.assertIn(f'data-status="{state}"', page)
                self.assertIn(detail, page)
                self.assertIn("Checked <time", page)
                self.assertNotIn("/tmp/private", page)

    def test_bounded_findings_and_no_local_paths(self):
        issues = [{"message": "/tmp/tmpxyz.json: invalid field " + "x" * 300}] * 7
        page = self.build(validation={"valid": False, "errors": issues, "warnings": ["Check type"]})
        self.assertIn('data-status="error"', page)
        self.assertEqual(page.count("invalid field"), 5)
        self.assertNotIn("/tmp/", page)
        self.assertNotIn("x" * 241, page)
        self.assertIn("3 more", page)
