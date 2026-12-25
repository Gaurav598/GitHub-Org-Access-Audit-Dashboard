"""Small read-only GitHub REST client with bounded pagination and retries."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

from . import __version__

API = "https://api.github.com"
API_VERSION = "2026-03-10"
MAX_RETRY_DELAY_SECONDS = 4


def _header(headers, name: str, default: str = "") -> str:
    if not headers:
        return default
    target = name.lower()
    for key, value in headers.items():
        if key.lower() == target:
            return str(value)
    return default


def _retry_delay(attempt: int, headers) -> float:
    raw = _header(headers, "Retry-After").strip()
    if raw.isdigit():
        return min(int(raw), MAX_RETRY_DELAY_SECONDS)
    if raw:
        try:
            target = parsedate_to_datetime(raw)
            if target.tzinfo is None:
                target = target.replace(tzinfo=timezone.utc)
            delta = (target - datetime.now(timezone.utc)).total_seconds()
            return max(0.0, min(delta, MAX_RETRY_DELAY_SECONDS))
        except (TypeError, ValueError, OverflowError):
            pass
    return min(2 ** attempt, MAX_RETRY_DELAY_SECONDS)


class AuditAPIError(RuntimeError):
    """Safe, actionable API failure without response bodies or credentials."""


class GitHubAPI:
    def __init__(self, token: str, *, opener=urlopen, sleep=time.sleep, timeout=15, retries=2):
        if not token or not token.strip():
            raise ValueError("GITHUB_TOKEN is required for live collection")
        self.token = token.strip()
        self.opener, self.sleep = opener, sleep
        self.timeout, self.retries = timeout, retries

    def get(self, path: str):
        url = urljoin(API + "/", path.lstrip("/"))
        if urlparse(url).netloc != "api.github.com" or not url.startswith(API + "/"):
            raise ValueError("API path must remain on api.github.com")
        request = Request(url, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + self.token,
            "User-Agent": f"org-access-audit/{__version__}",
            "X-GitHub-Api-Version": API_VERSION,
        }, method="GET")
        for attempt in range(self.retries + 1):
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    return json.load(response), dict(response.headers)
            except HTTPError as error:
                remaining = _header(error.headers, "X-RateLimit-Remaining")
                retry_after = _header(error.headers, "Retry-After")
                retryable = (
                    error.code in (429, 500, 502, 503, 504)
                    or (error.code == 403 and (remaining == "0" or bool(retry_after)))
                )
                if retryable and attempt < self.retries:
                    delay = _retry_delay(attempt, error.headers)
                    error.close()
                    self.sleep(delay)
                    continue
                if error.code in (401, 403):
                    if remaining == "0" or retry_after:
                        detail = "rate limit exhausted"
                    else:
                        detail = "token invalid or insufficient read permissions"
                elif error.code == 404:
                    detail = "resource unavailable or not visible to this token"
                elif error.code == 410:
                    detail = "resource withdrawn or no longer available"
                else:
                    detail = "request failed"
                error.close()
                raise AuditAPIError(f"GitHub API {error.code}: {detail} ({urlparse(url).path})") from None
            except (URLError, TimeoutError, OSError):
                if attempt < self.retries:
                    self.sleep(min(2 ** attempt, MAX_RETRY_DELAY_SECONDS))
                    continue
                raise AuditAPIError("GitHub API network failure; check connectivity and retry") from None
            except (ValueError, json.JSONDecodeError):
                raise AuditAPIError("GitHub API returned invalid JSON") from None
        raise AuditAPIError("GitHub API retry limit reached")

    def pages(self, path: str, *, max_pages=5):
        if not 1 <= max_pages <= 20:
            raise ValueError("max_pages must be between 1 and 20")
        url = path
        items = []
        for _ in range(max_pages):
            data, headers = self.get(url)
            if not isinstance(data, list):
                raise AuditAPIError("Expected a list from GitHub API")
            items.extend(data)
            match = re.search(r'<([^>]+)>;\s*rel="next"', _header(headers, "Link"))
            if not match:
                return items, False
            url = match.group(1)
            if not url.startswith(API + "/"):
                raise AuditAPIError("Pagination link escaped api.github.com")
        return items, True
