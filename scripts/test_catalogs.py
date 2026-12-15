"""Offline regression tests for the rendered Pages site."""

import io
import json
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
            self.assertEqual(catalogs.cmd_build(Namespace(fetch=fetch, out=out, a2a_report=None)), 0)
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
        self.assertNotIn('Warnings (', page)
        self.assertNotIn('aria-label="Response status"', page)
        self.assertNotIn('Checks cover catalog files', page)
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
        self.assertIn('Warnings (1)', page)
        self.assertIn('&lt;b&gt;issue&lt;/b&gt;', page)
        self.assertNotIn('<b>issue</b>', page)

    def test_unexpected_content_type_is_a_nonblocking_warning(self):
        page = self.build(response=(b'{"entries":[{}]}', "text/plain"))
        self.assertIn('Warnings (1)', page)
        self.assertIn('data-status="warning"', page)
        self.assertIn('text/plain', page)
        self.assertNotIn('Errors (', page)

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

    def test_optional_report_joins_exact_nested_url_and_escapes_names(self):
        url = "https://example.org/nested"
        entry = catalogs.Entry(0, {"url": "https://example.org"}, remote={"nested": [url, url]})
        other = catalogs.Entry(1, {"url": url + "-other"})
        report = {
            "source": catalogs.SITE_URL + "/ai-catalog.json",
            "checked": "2026-12-15T10:22:11Z",
            "agents": [{"identifier": "urn:example", "name": "<script>", "catalog": url,
                        "status": "auth required", "cardStatus": "valid"}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "check.json"
            path.write_text(json.dumps(report))
            catalogs.attach_a2a([entry, other], path)
        self.assertEqual(catalogs.render_agents(other), "")
        self.assertEqual(len(entry.agents), 1)
        detail = catalogs.render_agents(entry)
        self.assertIn("10:22 UTC", detail)
        self.assertIn("&lt;script&gt;", detail)
        self.assertIn("Authentication required", detail)
        self.assertEqual(catalogs.check_status(entry), "unchecked")

    def test_foreign_or_broken_report_can_never_mark_an_agent_as_responding(self):
        entry = catalogs.Entry(0, {"url": "https://example.org"})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "check.json"
            for content in ['{"source": "other"}', "not json", "null"]:
                path.write_text(content)
                catalogs.attach_a2a([entry], path)
                self.assertEqual(catalogs.render_agents(entry), "")

    def test_tag_requires_consistent_interface_evidence(self):
        def agent(result, card="valid"):
            return {"status": result, "cardStatus": card, "checks": [{"url": "https://example.org", "status": result}]}

        for agents, state in [
            ([agent("responds")], "responds"),
            ([agent("unreachable")], "offline"),
            ([agent("auth required")], "unknown"),
            ([agent("payment required")], "unknown"),
            ([agent("inconclusive")], "unknown"),
            ([agent("unreachable", "unverified")], "unknown"),
            ([agent("invalid card", "invalid")], "review"),
            ([agent("responds"), agent("unreachable")], "review"),
        ]:
            with self.subTest(state=state, agents=agents):
                entry = catalogs.Entry(7, {"tags": ["mcp", "a2a"]}, agents=agents)
                tags = catalogs.render_tags(entry)
                self.assertIn(f'agent-tag signal {state}"', tags)
                self.assertEqual(tags.count("agent-tag"), 1)
                self.assertIn('aria-controls="agents-7"', tags)
                self.assertIn("<li>mcp</li>", tags)
        self.assertEqual(catalogs.render_tags(catalogs.Entry(0, {"tags": ["a2a"]})), "<li>a2a</li>")

    def test_report_keeps_data_and_only_adds_a_legend_to_the_header(self):
        url = "https://example.org/catalog"
        entry = catalogs.Entry(0, {"url": url, "identifier": "urn:listing"})
        check = {"url": "https://example.org/agent", "endpoint": "https://example.org/agent",
                 "binding": "JSONRPC", "version": "1.0", "status": "responds", "http": 200,
                 "rpcError": -32001, "extra": "private"}
        agents = [{"catalog": url, "identifier": name, "cardStatus": "valid", "status": "responds",
                   "checks": [check]} for name in ("one", "two")]
        report = {"source": catalogs.SITE_URL + "/ai-catalog.json", "checked": "2026-12-15T11:40:00Z",
                  "agents": agents, "probe": True}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "check.json"
            path.write_text(json.dumps(report))
            catalogs.attach_a2a([entry], path)
            html = catalogs.check_summary([entry])
            self.assertIn('aria-label="Response status"', html)
            for label in ("Respond", "Unreachable", "Review", "Unconfirmed"):
                self.assertIn(f">{label}</span>", html)
            for removed in ("A2A only", "interfaces queried", "a2a-results.json", "Checks cover catalog files"):
                self.assertNotIn(removed, html)
            details = catalogs.render_agents(entry)
            self.assertIn('<ul tabindex="0" aria-label="A2A results">', details)
            self.assertLess(details.index("</summary>"), details.index("<ul"))
            self.assertLess(details.index("</ul>"), details.index('href="a2a-results.json" download'))
            self.assertIn("RPC -32001", details)
            self.assertIn("agent-tag signal responds", catalogs.render_tags(entry))
            results = catalogs.a2a_results([entry])
            self.assertEqual(len(results), 2)
            self.assertNotIn("private", json.dumps(results))
            self.assertNotIn("https://example.org/agent", json.dumps(results))
            report["probe"] = False
            path.write_text(json.dumps(report))
            other = catalogs.Entry(1, {"url": url})
            catalogs.attach_a2a([other], path)
            self.assertIn("agent-tag signal unknown", catalogs.render_tags(other))
