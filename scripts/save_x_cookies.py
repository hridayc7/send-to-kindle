#!/usr/bin/env python3
"""Interactive helper to log into X/Twitter once and export Playwright cookies.

Saves cookies to `cookies.json` (for local use) and prints a base64-encoded
`X_COOKIES_B64` value ready to paste into Google Cloud Run secrets or env vars.

Usage:
    python scripts/save_x_cookies.py
    python scripts/save_x_cookies.py --output cookies.json --print-b64
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path
from typing import Any

LOGIN_URL = "https://x.com/i/flow/login"
X_COOKIE_DOMAINS = ("x.com", "twitter.com")


def filter_x_cookies(cookies: list[dict[str, Any]], include_all: bool = False) -> list[dict[str, Any]]:
    """Keep only X/Twitter domain cookies unless include_all is True."""
    if include_all:
        return cookies
    return [
        cookie
        for cookie in cookies
        if any(
            domain in str(cookie.get("domain", "")).lower()
            for domain in X_COOKIE_DOMAINS
        )
    ]


def encode_cookies_b64(cookies: list[dict[str, Any]]) -> str:
    """Encode a cookies list as a compact single-line base64 string for X_COOKIES_B64."""
    payload = json.dumps(cookies, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(payload).decode("ascii")


def save_cookies_interactive(
    output_path: Path,
    *,
    include_all: bool = False,
    print_b64: bool = True,
) -> Path:
    """Launch a headed Chromium browser so the user can log into X, then save cookies."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise SystemExit(
            "Playwright is not installed. Run:\n"
            "  pip install playwright && playwright install chromium"
        ) from exc

    print(f"Launching Chromium -> {LOGIN_URL}")
    print("1. Complete the X/Twitter login in the opened browser window.")
    print("2. Wait until your home feed loads.")
    print("3. Return to this terminal and press ENTER to save cookies.\n")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            page = context.new_page()
            page.goto(LOGIN_URL, wait_until="domcontentloaded")

            input("Press ENTER after you have finished logging into X... ")

            all_cookies = context.cookies()
            cookies = filter_x_cookies(all_cookies, include_all=include_all)
            if not cookies:
                print("Warning: No X/Twitter cookies were captured; saving all cookies instead.")
                cookies = all_cookies

            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(cookies, indent=2), encoding="utf-8")
            print(f"\nSaved {len(cookies)} cookies to {output_path.resolve()}")

            if print_b64:
                b64_value = encode_cookies_b64(cookies)
                print("\n--- Cloud Run X_COOKIES_B64 (copy the line below) ---")
                print(b64_value)
                print("-----------------------------------------------------")
        finally:
            browser.close()

    return output_path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Log into X/Twitter in Chromium and save cookies for Playwright scraping."
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("cookies.json"),
        help="Path to write cookies JSON file (default: cookies.json).",
    )
    parser.add_argument(
        "--all-domains",
        action="store_true",
        help="Save cookies for all visited domains instead of filtering to x.com/twitter.com.",
    )
    parser.add_argument(
        "--no-print-b64",
        action="store_true",
        help="Do not print the base64-encoded X_COOKIES_B64 value to stdout.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    save_cookies_interactive(
        args.output,
        include_all=args.all_domains,
        print_b64=not args.no_print_b64,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
