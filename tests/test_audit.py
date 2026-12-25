import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from org_audit import __version__
from org_audit.api import API_VERSION, AuditAPIError, GitHubAPI
from org_audit.cli import main
from org_audit.collector import collect, validate_org
from org_audit.dashboard import render
from org_audit.review import recommend

NOW = datetime(2026, 12, 26, tzinfo=timezone.utc)


class Response:
    def __init__(self, payload, headers=None):
        self.payload = json.dumps(payload).encode()
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return self.payload


class API(unittest.TestCase):
    def test_get_is_read_only_versioned_and_token_not_in_url(self):
        seen = []

        def open_(request, timeout):
            seen.append((
                request.get_method(),
                request.full_url,
                request.get_header("Authorization"),
                request.get_header("X-github-api-version"),
                request.get_header("User-agent"),
                timeout,
            ))
            return Response([])

        api = GitHubAPI("secret-example", opener=open_, retries=0)
        self.assertEqual(api.get("/orgs/demo/repos")[0], [])
        self.assertEqual(seen[0][0], "GET")
        self.assertNotIn("secret-example", seen[0][1])
        self.assertEqual(seen[0][2], "Bearer secret-example")
        self.assertEqual(seen[0][3], API_VERSION)
        self.assertEqual(seen[0][3], "2026-03-10")
        self.assertEqual(seen[0][4], f"org-access-audit/{__version__}")
        with self.assertRaises(ValueError):
            api.get("https://attacker.invalid/steal")

    def test_pagination_case_insensitive_link_and_cap(self):
        calls = []

        def open_(request, timeout):
            calls.append(request.full_url)
            if len(calls) == 1:
                return Response([1], {"link": '<https://api.github.com/page2?after=cursor1>; rel="next"'})
            return Response([2])

        api = GitHubAPI("token", opener=open_, retries=0)
        self.assertEqual(api.pages("/page1"), ([1, 2], False))
        calls.clear()
        self.assertEqual(api.pages("/page1", max_pages=1), ([1], True))

    def test_server_error_retries_only_within_limit(self):
        attempts = []

        def flaky(request, timeout):
            attempts.append(request.get_method())
            if len(attempts) == 1:
                raise HTTPError(request.full_url, 503, "unavailable", {}, io.BytesIO(b""))
            return Response([{"ok": True}])

        api = GitHubAPI("test-token", opener=flaky, retries=1, sleep=lambda _: None)
        self.assertEqual(api.get("/orgs/demo/repos")[0], [{"ok": True}])
        self.assertEqual(attempts, ["GET", "GET"])

    def test_rate_limit_retry_after_is_bounded(self):
        attempts = []
        sleeps = []

        def limited(request, timeout):
            attempts.append(request.get_method())
            if len(attempts) == 1:
                raise HTTPError(
                    request.full_url,
                    429,
                    "too many requests",
                    {"Retry-After": "120"},
                    io.BytesIO(b""),
                )
            return Response([{"ok": True}])

        api = GitHubAPI("test-token", opener=limited, retries=1, sleep=sleeps.append)
        self.assertEqual(api.get("/orgs/demo/repos")[0], [{"ok": True}])
        self.assertEqual(sleeps, [4])

    def test_rate_limit_http_date_retry_after_is_bounded(self):
        attempts = []
        sleeps = []
        future = format_datetime(datetime.now(timezone.utc) + timedelta(minutes=5), usegmt=True)

        def limited(request, timeout):
            attempts.append(request.get_method())
            if len(attempts) == 1:
                raise HTTPError(
                    request.full_url,
                    429,
                    "too many requests",
                    {"Retry-After": future},
                    io.BytesIO(b""),
                )
            return Response([{"ok": True}])

        api = GitHubAPI("test-token", opener=limited, retries=1, sleep=sleeps.append)
        self.assertEqual(api.get("/orgs/demo/repos")[0], [{"ok": True}])
        self.assertEqual(sleeps, [4.0])

    def test_auth_error_and_gone_are_not_retried(self):
        calls = []

        def denied(request, timeout):
            calls.append(request.get_method())
            raise HTTPError(request.full_url, 403, "denied", {}, io.BytesIO(b'{"message":"secret-example"}'))

        api = GitHubAPI("secret-example", opener=denied, retries=2, sleep=lambda _: None)
        with self.assertRaisesRegex(AuditAPIError, "insufficient read permissions") as caught:
            api.get("/orgs/demo/repos")
        self.assertNotIn("secret-example", str(caught.exception))
        self.assertEqual(calls, ["GET"])

        calls.clear()

        def withdrawn(request, timeout):
            calls.append(request.get_method())
            raise HTTPError(request.full_url, 410, "gone", {}, io.BytesIO(b""))

        api = GitHubAPI("secret-example", opener=withdrawn, retries=2, sleep=lambda _: None)
        with self.assertRaisesRegex(AuditAPIError, "withdrawn"):
            api.get("/repos/demo/api/dependabot/alerts/1")
        self.assertEqual(calls, ["GET"])


class Review(unittest.TestCase):
    def setUp(self):
        self.repo = {"name": "api", "created_at": "2025-01-01T00:00:00Z", "archived": False}
        self.grants = [{"login": "alex", "permission": "admin", "outside": True}]

    def test_owner_bot_new_and_archived_excluded(self):
        self.assertEqual(recommend(self.repo, self.grants, {}, {"alex"}, now=NOW), [])
        self.assertEqual(recommend(self.repo, [{"login": "ci[bot]", "permission": "admin"}], {}, set(), now=NOW), [])
        self.assertEqual(recommend(self.repo, [{"login": "release-helper", "permission": "admin", "type": "Bot"}], {}, set(), now=NOW), [])
        self.assertEqual(recommend({**self.repo, "archived": True}, self.grants, {}, set(), now=NOW), [])
        self.assertEqual(recommend({**self.repo, "created_at": "2026-12-15T00:00:00Z"}, self.grants, {}, set(), now=NOW), [])

    def test_evidence_and_uncertainty(self):
        self.assertEqual(recommend(self.repo, self.grants, {"alex": {"commits": 1}}, set(), now=NOW), [])
        result = recommend(self.repo, self.grants, {}, set(), now=NOW, evidence_complete=False)
        self.assertEqual(result[0]["severity"], "high")
        self.assertIn("incomplete", result[0]["uncertainty"])
        self.assertIn("Confirm", result[0]["action"])


class Collector(unittest.TestCase):
    def test_invalid_org(self):
        with self.assertRaises(ValueError):
            validate_org("../other")

    def test_partial_data_suppresses_recommendation_and_records_api_version(self):
        seen_paths = []

        class Fake:
            def pages(self, path, *, max_pages):
                seen_paths.append(path)
                if "outside_collaborators" in path:
                    raise AuditAPIError("forbidden")
                if path.endswith("repos?type=all&per_page=100"):
                    return ([{"name": "api", "created_at": "2025-01-01T00:00:00Z", "html_url": "https://github.com/demo/api"}], False)
                if "collaborators?" in path:
                    return ([{"login": "alex", "role_name": "admin", "type": "User"}], False)
                return ([], False)

        result = collect(Fake(), "demo")
        self.assertEqual(result["api_version"], API_VERSION)
        self.assertEqual(result["recommendations"], [])
        self.assertTrue(result["warnings"])
        self.assertIn("suppressed", result["notes"][0])
        self.assertTrue(any("pulls?state=all&sort=created&direction=desc&per_page=100" in p for p in seen_paths))

    def test_listing_failure_is_fatal(self):
        class Fake:
            def pages(self, *a, **kw):
                raise AuditAPIError("not accessible")

        with self.assertRaises(AuditAPIError):
            collect(Fake(), "demo")


class DashboardCLI(unittest.TestCase):
    def test_escaped_output_csp_pills_and_blocked_external_link(self):
        data = {
            "mode": "mock",
            "organization": "<script>alert(1)</script>",
            "api_version": "2026-03-10",
            "repositories": [{"name": "<img src=x>", "url": "javascript:alert(1)"}],
            "advisories": [{
                "repo": "api",
                "severity": "critical",
                "package": "pkg",
                "ecosystem": "npm",
                "version_requirement": "< 2.0.0",
                "summary": "Test",
                "created_at": "2026-12-18T00:00:00Z",
            }],
        }
        html = render(data)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;img src=x&gt;", html)
        self.assertNotIn('href="javascript:', html)
        self.assertIn("Content-Security-Policy", html)
        self.assertIn("img-src data:", html)
        self.assertIn("data:image/svg+xml", html)
        self.assertIn("GitHub REST API 2026-03-10", html)
        self.assertIn('class="pill critical"', html)
        self.assertIn("pkg (npm)", html)
        self.assertIn("&lt; 2.0.0", html)
        self.assertIn('data-filter-target="repo-table"', html)
        self.assertIn('data-export-name="advisories.csv"', html)
        self.assertIn('data-chip="outside"', html)
        self.assertIn('id="theme-toggle"', html)
        self.assertIn('class="breakdown"', html)
        self.assertIn("csvSafe", html)

    def test_mock_generates_and_live_without_token_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.assertEqual(main(["mock", "--out", str(out)]), 0)
            self.assertIn("northstar-demo", (out / "dashboard.html").read_text(encoding="utf-8"))
            payload = json.loads((out / "audit.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["mode"], "mock")
            self.assertEqual(payload["api_version"], "2026-03-10")
            with patch.dict(os.environ, {"GITHUB_TOKEN": ""}):
                self.assertEqual(main(["live", "--org", "demo", "--out", str(out)]), 2)
            self.assertEqual(json.loads((out / "audit.json").read_text(encoding="utf-8"))["mode"], "mock")


if __name__ == "__main__":
    unittest.main()
