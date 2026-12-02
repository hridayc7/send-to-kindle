"""Timeless E-Ink HTML pages for /privacy, /support, and /terms (App Store Review ready)."""

from __future__ import annotations

import html


def _render_shell(*, title: str, eyebrow: str, heading: str, body_html: str, contact_email: str) -> str:
    safe_title = html.escape(title)
    safe_eyebrow = html.escape(eyebrow)
    safe_heading = html.escape(heading)
    safe_email = html.escape(contact_email)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_title} — InkStill</title>
  <style>
    :root {{
      --paper: #ffffff;
      --paper-subtle: #f8f8f6;
      --ink: #111111;
      --ink-mid: #444444;
      --ink-muted: #767676;
      --rule: #dfdfda;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 40px 20px 80px;
      background: var(--paper);
      color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      line-height: 1.65;
      -webkit-font-smoothing: antialiased;
    }}
    main {{
      max-width: 720px;
      margin: 0 auto;
    }}
    header {{
      border-bottom: 1.5px solid var(--ink);
      padding-bottom: 20px;
      margin-bottom: 32px;
    }}
    .eyebrow {{
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.14em;
      text-transform: uppercase;
      color: var(--ink-muted);
      margin: 0 0 8px;
    }}
    h1 {{
      font-family: Georgia, "Times New Roman", serif;
      font-size: 34px;
      line-height: 1.15;
      margin: 0 0 10px;
      letter-spacing: -0.01em;
    }}
    .updated {{
      font-size: 13px;
      color: var(--ink-muted);
      margin: 0;
    }}
    h2 {{
      font-family: Georgia, "Times New Roman", serif;
      font-size: 21px;
      margin: 32px 0 10px;
      padding-top: 18px;
      border-top: 1px solid var(--rule);
    }}
    h2:first-of-type {{
      border-top: none;
      padding-top: 0;
      margin-top: 0;
    }}
    p, li {{
      font-size: 15.5px;
      color: var(--ink-mid);
    }}
    ul, ol {{
      padding-left: 22px;
    }}
    li {{ margin-bottom: 8px; }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 13.5px;
      background: var(--paper-subtle);
      border: 1px solid var(--rule);
      padding: 2px 6px;
      color: var(--ink);
    }}
    .callout {{
      background: var(--paper-subtle);
      border: 1.5px solid var(--ink);
      padding: 16px 18px;
      margin: 20px 0;
    }}
    .callout strong {{ color: var(--ink); }}
    a {{
      color: var(--ink);
      text-decoration: underline;
      text-underline-offset: 3px;
    }}
    footer {{
      margin-top: 48px;
      padding-top: 20px;
      border-top: 1px solid var(--rule);
      display: flex;
      flex-wrap: wrap;
      gap: 16px;
      justify-content: space-between;
      font-size: 13px;
      color: var(--ink-muted);
    }}
    nav {{ display: flex; gap: 16px; }}
  </style>
</head>
<body>
  <main>
    <header>
      <p class="eyebrow">{safe_eyebrow}</p>
      <h1>{safe_heading}</h1>
      <p class="updated">InkStill · Personal E-Ink Reading Press</p>
    </header>
    {body_html}
    <footer>
      <span>Contact: <a href="mailto:{safe_email}">{safe_email}</a></span>
      <nav>
        <a href="/">Home</a>
        <a href="/privacy">Privacy Policy</a>
        <a href="/support">Support</a>
        <a href="/terms">Terms</a>
      </nav>
    </footer>
  </main>
</body>
</html>
"""


def render_privacy_html(contact_email: str) -> str:
    safe_email = html.escape(contact_email)
    body = f"""
    <p><strong>Effective Date:</strong> December 1, 2026</p>
    <p>
      InkStill (“we”, “our”, or “the App”) converts web articles, X/Twitter posts, notes, and screenshots
      into formatted EPUB books with custom monochrome covers for your Kindle or e-reader. We collect
      only the minimum information needed to operate your personal reading shelf.
    </p>

    <h2>1. Information We Collect</h2>
    <ul>
      <li><strong>Account Information:</strong> When you sign in with Apple or Google, we receive your unique account identifier, display name, and email address (including Apple Hide My Email relay addresses).</li>
      <li><strong>Kindle &amp; App Preferences:</strong> Your optional <code>@kindle.com</code> delivery address and preferred cover style (Ink Sketch, Woodcut Press, or Swiss Editorial).</li>
      <li><strong>Content You Submit:</strong> URLs, pasted text, or screenshots you explicitly send to InkStill to convert into EPUB books, along with the resulting EPUB files and cover thumbnails stored on your private shelf.</li>
      <li><strong>Push Notification Tokens:</strong> If you grant notification permission on iOS, we store your Apple Push Notification service (APNs) device token and Live Activity token solely to deliver progress updates and completion alerts.</li>
      <li><strong>Usage Counters:</strong> Daily and monthly conversion counts used to enforce fair-use quotas and prevent service abuse.</li>
    </ul>

    <h2>2. How We Use &amp; Process Your Information</h2>
    <ul>
      <li><strong>Article Extraction &amp; Formatting:</strong> Submitted URLs, text, and screenshots are processed via our cloud backend (Google Cloud Run) and the Google Gemini API to clean, typeset, and illustrate your EPUB book.</li>
      <li><strong>Delivery &amp; Storage:</strong> Your private shelf, preferences, and generated EPUBs are stored in Google Cloud Firestore isolated strictly to your user ID. If you configure a <code>@kindle.com</code> address, InkStill emails the generated <code>.epub</code> attachment to that address from <code>{safe_email}</code>.</li>
      <li><strong>Notifications:</strong> APNs tokens are used strictly to update your Lock Screen / Dynamic Island Live Activity and alert you when a book finishes pressing.</li>
    </ul>

    <h2>3. No Ads, No Selling, No Cross-App Tracking</h2>
    <p>
      We do <strong>not</strong> sell your personal data, display third-party advertisements, or track you
      across other companies’ apps or websites.
    </p>

    <h2>4. Data Retention &amp; Account Deletion</h2>
    <p>
      You can delete any individual book from your shelf at any time, or permanently delete your entire
      InkStill account, profile, push tokens, and private EPUB archive directly inside the app via
      <strong>Profile → Delete Account &amp; Archive</strong>. Books already delivered to your Amazon Kindle
      library remain under your control on Amazon.
    </p>

    <h2>5. Contact Us</h2>
    <p>
      Questions or privacy requests? Email us at <a href="mailto:{safe_email}">{safe_email}</a>.
    </p>
    """
    return _render_shell(
        title="Privacy Policy",
        eyebrow="LEGAL · PRIVACY",
        heading="Privacy Policy",
        body_html=body,
        contact_email=contact_email,
    )


def render_support_html(contact_email: str) -> str:
    safe_email = html.escape(contact_email)
    body = f"""
    <div class="callout">
      <strong>Need help or spotted a link that didn’t convert cleanly?</strong><br />
      Email <a href="mailto:{safe_email}">{safe_email}</a> with the article URL and we’ll take a look.
    </div>

    <h2>Quick Kindle Setup (60 Seconds)</h2>
    <ol>
      <li>Sign in to InkStill with Apple or Google and pick your favorite cover style.</li>
      <li>Open your <a href="https://www.amazon.com/hz/mycd/myx#/home/settings/pdoc" target="_blank" rel="noopener">Amazon Personal Document Settings</a>.</li>
      <li>Under <strong>Approved Personal Document E-mail List</strong>, add <code>{safe_email}</code>.</li>
      <li>Copy your <code>@kindle.com</code> address from <strong>Send-to-Kindle E-Mail Settings</strong> and paste it into InkStill.</li>
    </ol>
    <p>
      Don’t want to set up email delivery? Tap <strong>Skip for now</strong> during setup — InkStill still
      generates full EPUB books with custom 3:4 covers that you can export via <strong>Share .epub</strong>
      to the Kindle app, Apple Books, XTEINK, Kobo, or Files.
    </p>

    <h2>Frequently Asked Questions</h2>
    <ul>
      <li><strong>My book didn’t appear on my Kindle:</strong> Double-check that <code>{safe_email}</code> is listed in your Amazon Approved Personal Document E-mail List and that your Kindle is connected to Wi-Fi. You can also tap any book on your shelf and use <strong>Share .epub</strong> directly.</li>
      <li><strong>How do I share straight from Safari or X?</strong> Tap the iOS Share button on any web page or X post, choose <strong>InkStill</strong>, and tap <strong>Send to Kindle</strong>. Once queued, you can close the Share Sheet immediately — InkStill finishes in the cloud and updates your Dynamic Island &amp; notifications.</li>
      <li><strong>How do I change my cover design?</strong> Open the <strong>Profile</strong> icon in the top right to switch your default between <em>Ink Sketch</em>, <em>Woodcut Press</em>, and <em>Swiss Editorial</em>, or override per book above the Send bar.</li>
      <li><strong>How do I delete my account?</strong> Open <strong>Profile → Delete Account &amp; Archive</strong> inside the app to permanently erase your account and all stored books.</li>
    </ul>
    """
    return _render_shell(
        title="Support",
        eyebrow="HELP & SETUP",
        heading="InkStill Support",
        body_html=body,
        contact_email=contact_email,
    )


def render_terms_html(contact_email: str) -> str:
    safe_email = html.escape(contact_email)
    body = f"""
    <p><strong>Effective Date:</strong> December 1, 2026</p>
    <p>
      By using InkStill, you agree to use the service solely for personal, non-commercial reading and
      archiving of content you have the right to access.
    </p>
    <h2>1. Fair Use &amp; Quotas</h2>
    <p>
      Beta accounts include daily and monthly conversion limits to keep the press fast and reliable for
      everyone. Automated scraping, bulk abuse, or attempting to access internal/private network URLs is
      prohibited.
    </p>
    <h2>2. Content &amp; Availability</h2>
    <p>
      InkStill formats articles on a best-effort basis and is provided “as is” without warranty. Some
      websites or paywalled publications may restrict automated extraction.
    </p>
    <h2>3. Contact</h2>
    <p>
      For questions about these terms, reach out at <a href="mailto:{safe_email}">{safe_email}</a>.
    </p>
    """
    return _render_shell(
        title="Terms of Use",
        eyebrow="LEGAL · TERMS",
        heading="Terms of Use",
        body_html=body,
        contact_email=contact_email,
    )
