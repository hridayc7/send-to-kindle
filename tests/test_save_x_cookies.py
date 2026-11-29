"""Unit tests for scripts/save_x_cookies.py helpers."""

from __future__ import annotations

import base64
import json

from scripts.save_x_cookies import encode_cookies_b64, filter_x_cookies


def test_filter_and_encode_x_cookies():
    cookies = [
        {"name": "auth_token", "value": "abc", "domain": ".x.com", "path": "/"},
        {"name": "ct0", "value": "xyz", "domain": ".twitter.com", "path": "/"},
        {"name": "other", "value": "123", "domain": ".google.com", "path": "/"},
    ]
    filtered = filter_x_cookies(cookies)
    assert len(filtered) == 2
    assert {c["name"] for c in filtered} == {"auth_token", "ct0"}

    all_cookies = filter_x_cookies(cookies, include_all=True)
    assert len(all_cookies) == 3

    b64 = encode_cookies_b64(filtered)
    decoded = json.loads(base64.b64decode(b64).decode("utf-8"))
    assert decoded == filtered
