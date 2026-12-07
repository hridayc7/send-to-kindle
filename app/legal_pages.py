"""SimpleInk.app public landing page (with waitlist & demo video slot) and legal/support pages."""

from __future__ import annotations

import html


def render_landing_html(
    *,
    contact_email: str,
    waitlist_count: int = 0,
    testflight_url: str = "",
) -> str:
    safe_email = html.escape(contact_email)
    safe_tf = html.escape(testflight_url.strip())
    spots_left = max(0, 100 - waitlist_count)
    tf_button_html = (
        f'<a class="btn-secondary" href="{safe_tf}" target="_blank" rel="noopener">Join TestFlight Beta ↗</a>'
        if safe_tf
        else '<a class="btn-secondary" href="/app">Open Web App ↗</a>'
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>SimpleInk — Turn Articles &amp; X Posts into Kindle Books</title>
  <meta name="description" content="Send any web article, X post, note, or screenshot to your Kindle with clean editorial typography and custom monochrome E-Ink covers." />
  <link rel="icon" type="image/png" href="/static/simpleink-icon.png" />
  <style>
    :root {{
      --paper: #faf8f4;
      --card: #ffffff;
      --ink: #141413;
      --ink-mid: #4a4a47;
      --ink-muted: #787872;
      --rule: #e4e1d8;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--paper);
      color: var(--ink);
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      line-height: 1.6;
      -webkit-font-smoothing: antialiased;
    }}
    .wrap {{
      max-width: 960px;
      margin: 0 auto;
      padding: 0 24px;
    }}
    nav.topbar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 22px 0;
      border-bottom: 1px solid var(--rule);
    }}
    .brand {{
      display: flex;
      align-items: center;
      gap: 12px;
      text-decoration: none;
      color: var(--ink);
    }}
    .brand img {{
      width: 38px;
      height: 38px;
      border-radius: 9px;
      border: 1px solid var(--rule);
    }}
    .brand span {{
      font-family: Georgia, "Times New Roman", serif;
      font-size: 21px;
      font-weight: 700;
      letter-spacing: -0.01em;
    }}
    .nav-links {{
      display: flex;
      align-items: center;
      gap: 22px;
      font-size: 14px;
    }}
    .nav-links a {{
      color: var(--ink-mid);
      text-decoration: none;
    }}
    .nav-links a:hover {{ color: var(--ink); }}

    .hero {{
      padding: 68px 0 52px;
      text-align: center;
      max-width: 720px;
      margin: 0 auto;
    }}
    .pill {{
      display: inline-block;
      font-size: 12px;
      font-weight: 600;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      padding: 6px 12px;
      border: 1px solid var(--ink);
      background: var(--card);
      margin-bottom: 22px;
    }}
    h1 {{
      font-family: Georgia, "Times New Roman", serif;
      font-size: clamp(36px, 6vw, 56px);
      line-height: 1.08;
      letter-spacing: -0.02em;
      margin: 0 0 18px;
    }}
    .lead {{
      font-size: 18px;
      color: var(--ink-mid);
      margin: 0 auto 30px;
      max-width: 580px;
    }}

    .waitlist-card {{
      background: var(--card);
      border: 1.5px solid var(--ink);
      padding: 22px;
      max-width: 540px;
      margin: 0 auto 18px;
      box-shadow: 5px 5px 0 var(--ink);
      text-align: left;
    }}
    .waitlist-form {{
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
    }}
    .waitlist-form input {{
      flex: 1;
      min-width: 210px;
      padding: 13px 14px;
      font-size: 15px;
      border: 1.5px solid var(--ink);
      background: var(--paper);
      color: var(--ink);
      outline: none;
    }}
    .btn-primary {{
      padding: 13px 22px;
      font-size: 15px;
      font-weight: 600;
      background: var(--ink);
      color: #ffffff;
      border: 1.5px solid var(--ink);
      cursor: pointer;
    }}
    .btn-primary:hover {{ opacity: 0.9; }}
    .btn-secondary {{
      display: inline-block;
      padding: 10px 18px;
      font-size: 14px;
      font-weight: 600;
      color: var(--ink);
      background: var(--card);
      border: 1px solid var(--ink);
      text-decoration: none;
      margin-top: 8px;
    }}
    .waitlist-meta {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-top: 10px;
      font-size: 12.5px;
      color: var(--ink-muted);
    }}
    #waitlist-status {{
      margin-top: 10px;
      font-size: 14px;
      font-weight: 600;
      color: var(--ink);
      display: none;
    }}

    .video-section {{
      padding: 20px 0 64px;
    }}
    .video-frame {{
      background: var(--card);
      border: 1.5px solid var(--ink);
      padding: 18px;
      box-shadow: 6px 6px 0 var(--ink);
    }}
    .video-slot {{
      position: relative;
      width: 100%;
      aspect-ratio: 16 / 9;
      background: #141413;
      color: #faf8f4;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }}
    .video-slot video {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: none;
    }}
    .video-placeholder {{
      text-align: center;
      padding: 28px;
      max-width: 520px;
    }}
    .play-ring {{
      width: 68px;
      height: 68px;
      border-radius: 50%;
      border: 2px solid #faf8f4;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-size: 24px;
      margin-bottom: 16px;
    }}
    .video-placeholder h3 {{
      font-family: Georgia, serif;
      font-size: 24px;
      margin: 0 0 8px;
    }}
    .video-placeholder p {{
      color: #c8c5bc;
      font-size: 14.5px;
      margin: 0;
    }}

    .grid-3 {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
      gap: 20px;
      padding: 16px 0 64px;
    }}
    .feature {{
      background: var(--card);
      border: 1px solid var(--rule);
      padding: 24px;
    }}
    .feature .num {{
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px;
      color: var(--ink-muted);
      letter-spacing: 0.12em;
    }}
    .feature h3 {{
      font-family: Georgia, serif;
      font-size: 20px;
      margin: 8px 0 8px;
    }}
    .feature p {{
      font-size: 14.5px;
      color: var(--ink-mid);
      margin: 0;
    }}

    footer {{
      border-top: 1px solid var(--rule);
      padding: 28px 0 52px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      gap: 16px;
      font-size: 13.5px;
      color: var(--ink-muted);
    }}
    footer a {{
      color: var(--ink-mid);
      text-decoration: none;
    }}
    footer a:hover {{ text-decoration: underline; }}
  </style>
</head>
<body>
  <div class="wrap">
    <nav class="topbar">
      <a class="brand" href="/">
        <img src="/static/simpleink-icon.png" alt="SimpleInk" />
        <span>SimpleInk</span>
      </a>
      <div class="nav-links">
        <a href="#how-it-works">How it works</a>
        <a href="/support">Support</a>
        <a href="/privacy">Privacy</a>
        <a href="/app">Web Press</a>
      </div>
    </nav>

    <section class="hero">
      <div class="pill">Developer Beta · First 100 Spots</div>
      <h1>Your internet reading, typeset for E-Ink.</h1>
      <p class="lead">
        Share any web article, X post, essay, or screenshot from your iPhone.
        SimpleInk formats it into a distraction-free Kindle EPUB with a custom
        monochrome cover — and delivers it straight to your Kindle.
      </p>

      <div class="waitlist-card">
        <form class="waitlist-form" id="waitlist-form">
          <input type="email" id="waitlist-email" required placeholder="you@domain.com" autocomplete="email" />
          <button type="submit" class="btn-primary" id="waitlist-btn">Join Beta Waitlist</button>
        </form>
        <div id="waitlist-status"></div>
        <div class="waitlist-meta">
          <span id="spots-label">{waitlist_count} signed up · {spots_left} of 100 dev beta spots open</span>
          <span>iOS · macOS · Kindle · Kobo</span>
        </div>
      </div>

      {tf_button_html}
    </section>

    <section class="video-section" id="how-it-works">
      <div class="video-frame">
        <div class="video-slot">
          <video id="demo-video" controls playsinline preload="metadata" poster="/static/simpleink-icon.png">
            <source src="/static/demo.mp4" type="video/mp4" />
          </video>
          <div class="video-placeholder" id="video-placeholder">
            <div class="play-ring">▶</div>
            <h3>See SimpleInk in 20 seconds</h3>
            <p>
              Tap Share in Safari or X → close immediately while SimpleInk typesets &amp; draws a
              3:4 monochrome cover → get a notification the second it arrives on your Kindle.
            </p>
          </div>
        </div>
      </div>
    </section>

    <section class="grid-3">
      <div class="feature">
        <div class="num">01 · ONE-TAP SHARE</div>
        <h3>Fire-and-forget from iOS</h3>
        <p>Share directly from Safari, X, or Substack. Close the sheet right away — our cloud queue finishes pressing and sends you a push notification when it’s ready.</p>
      </div>
      <div class="feature">
        <div class="num">02 · 3 E-INK COVER STYLES</div>
        <h3>Art that belongs on a Kindle</h3>
        <p>Choose Editorial Fine-Liner, Vintage Woodcut Press, or Swiss Typography. Articles with hero images automatically inspire custom monochrome cover art.</p>
      </div>
      <div class="feature">
        <div class="num">03 · PERSONAL SENDER</div>
        <h3>Private Kindle delivery &amp; .epub</h3>
        <p>Every reader gets their own dedicated sender address for Amazon’s Approved List — or skip email setup completely and export DRM-free .epub files to any e-reader.</p>
      </div>
    </section>

    <footer>
      <span>© 2026 SimpleInk · <a href="mailto:{safe_email}">{safe_email}</a></span>
      <div class="nav-links">
        <a href="/privacy">Privacy Policy</a>
        <a href="/support">Support</a>
        <a href="/terms">Terms</a>
      </div>
    </footer>
  </div>

  <script>
    // Auto-reveal <video> when /static/demo.mp4 is uploaded
    const vid = document.getElementById('demo-video');
    const ph = document.getElementById('video-placeholder');
    fetch('/static/demo.mp4', {{ method: 'HEAD' }}).then(r => {{
      if (r.ok) {{
        vid.style.display = 'block';
        ph.style.display = 'none';
      }}
    }}).catch(() => {{}});

    const form = document.getElementById('waitlist-form');
    const emailInput = document.getElementById('waitlist-email');
    const btn = document.getElementById('waitlist-btn');
    const statusEl = document.getElementById('waitlist-status');
    const spotsEl = document.getElementById('spots-label');

    form.addEventListener('submit', async (e) => {{
      e.preventDefault();
      const email = emailInput.value.trim();
      if (!email) return;
      btn.disabled = true;
      btn.textContent = 'Joining…';
      statusEl.style.display = 'none';
      try {{
        const resp = await fetch('/api/waitlist', {{
          method: 'POST',
          headers: {{ 'Content-Type': 'application/json' }},
          body: JSON.stringify({{ email }})
        }});
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || 'Could not join waitlist.');
        statusEl.textContent = data.already_joined
          ? 'You’re already on the SimpleInk developer beta list!'
          : `You’re in! Spot #${{data.count}} reserved on the SimpleInk developer beta.`;
        statusEl.style.display = 'block';
        emailInput.value = '';
        const left = Math.max(0, 100 - data.count);
        spotsEl.textContent = `${{data.count}} signed up · ${{left}} of 100 dev beta spots open`;
      }} catch (err) {{
        statusEl.textContent = err.message;
        statusEl.style.display = 'block';
      }} finally {{
        btn.disabled = false;
        btn.textContent = 'Join Beta Waitlist';
      }}
    }});
  </script>
</body>
</html>
"""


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
  <title>{safe_title} — SimpleInk</title>
  <link rel="icon" type="image/png" href="/static/simpleink-icon.png" />
  <style>
    :root {{
      --paper: #faf8f4;
      --paper-subtle: #ffffff;
      --ink: #141413;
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
      <p class="updated">SimpleInk · simpleink.app</p>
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
    <p><strong>Effective Date:</strong> December 6, 2026</p>
    <p>
      SimpleInk (“we”, “our”, or “the App”) converts web articles, X/Twitter posts, notes, and screenshots
      into formatted EPUB books with custom monochrome covers for your Kindle or e-reader. We collect
      only the minimum information needed to operate your personal reading shelf.
    </p>

    <h2>1. Information We Collect</h2>
    <ul>
      <li><strong>Account Information:</strong> When you sign in with Apple or Google, we receive your unique account identifier, display name, and email address (including Apple Hide My Email relay addresses).</li>
      <li><strong>Kindle &amp; App Preferences:</strong> Your optional <code>@kindle.com</code> delivery address, your pseudonymous SimpleInk sender address (e.g. <code>hamilton@mail.simpleink.app</code> — generated from literary and scientific thinkers rather than your real name), and preferred cover style.</li>
      <li><strong>Content You Submit:</strong> URLs, pasted text, or screenshots you explicitly send to SimpleInk to convert into EPUB books, along with the resulting EPUB files and cover thumbnails stored on your private shelf.</li>
      <li><strong>Push Notification Tokens:</strong> If you grant notification permission on iOS, we store your Apple Push Notification service (APNs) device token solely to notify you when a book finishes generating.</li>
      <li><strong>On-Device Cache:</strong> The iOS app caches your library metadata and cover thumbnails locally in its sandboxed app cache so your shelf opens instantaneously. Signing out or uninstalling the app removes this local cache.</li>
      <li><strong>Usage Counters &amp; Waitlist:</strong> Daily and monthly conversion counts used to enforce fair-use quotas, and email addresses submitted voluntarily to our beta waitlist.</li>
    </ul>

    <h2>2. How We Use &amp; Process Your Information</h2>
    <ul>
      <li><strong>Article Extraction &amp; Formatting:</strong> Submitted URLs, text, and screenshots are processed via our cloud backend (Google Cloud Run) and the Google Gemini API to clean, typeset, and illustrate your EPUB book.</li>
      <li><strong>Delivery &amp; Storage:</strong> Your private library, preferences, and generated EPUBs are stored in Google Cloud Firestore isolated strictly to your user ID. If you configure a <code>@kindle.com</code> address, SimpleInk emails the generated <code>.epub</code> attachment from your dedicated <code>@mail.simpleink.app</code> sender address via our transactional email provider (Resend) and processes delivery/bounce webhooks strictly to surface delivery issues to you.</li>
      <li><strong>Notifications:</strong> APNs tokens are used strictly to notify you when a book is delivered or ready to share.</li>
    </ul>

    <h2>3. Service Providers &amp; Sub-Processors</h2>
    <ul>
      <li><strong>Google Cloud (Cloud Run &amp; Cloud Firestore):</strong> Application hosting and private per-user library storage.</li>
      <li><strong>Google Gemini API:</strong> Editorial text cleanup, metadata extraction, and monochrome cover illustration.</li>
      <li><strong>Resend:</strong> Outbound delivery of generated <code>.epub</code> attachments to your configured <code>@kindle.com</code> address.</li>
      <li><strong>Apple &amp; Google Authentication / APNs:</strong> Sign in with Apple, Google Sign-In, and iOS push notifications.</li>
    </ul>

    <h2>4. No Ads, No Selling, No Cross-App Tracking</h2>
    <p>
      We do <strong>not</strong> sell your personal data, display third-party advertisements, or track you
      across other companies’ apps or websites.
    </p>

    <h2>5. Data Retention &amp; Account Deletion</h2>
    <p>
      You can delete any individual book from your library at any time, or permanently delete your entire
      SimpleInk account, profile, push tokens, and private EPUB archive directly inside the app via
      <strong>Profile → Delete Account &amp; Archive</strong>. Books already delivered to your Amazon Kindle
      library remain under your control on Amazon.
    </p>

    <h2>6. Contact Us</h2>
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
      <li>Sign in to SimpleInk with Apple or Google and pick your favorite cover style.</li>
      <li>Copy your personal SimpleInk sender address shown in the app (or <code>{safe_email}</code>).</li>
      <li>Open your <a href="https://www.amazon.com/hz/mycd/myx#/home/settings/pdoc" target="_blank" rel="noopener">Amazon Personal Document Settings</a> and add that address under <strong>Approved Personal Document E-mail List</strong>.</li>
      <li>Paste your <code>@kindle.com</code> address into SimpleInk and tap Save.</li>
    </ol>
    <p>
      Don’t want to set up email delivery? Tap <strong>Skip for now</strong> during setup — SimpleInk still
      generates full EPUB books with custom 3:4 covers that you can export via <strong>Share .epub</strong>
      to the Kindle app, Apple Books, XTEINK, Kobo, or Files.
    </p>

    <h2>Frequently Asked Questions</h2>
    <ul>
      <li><strong>My book didn’t appear on my Kindle:</strong> Make sure the sender address shown in your SimpleInk Profile is listed in your Amazon Approved Personal Document E-mail List and that your Kindle is connected to Wi-Fi. You can also tap any book in your library and use <strong>Share .epub</strong> directly.</li>
      <li><strong>Can I close Safari right after sharing?</strong> Yes! Once the Share Sheet queues your article, you can tap <strong>Close — Continues in Background</strong> — SimpleInk finishes in the cloud and sends you a push notification when your book is ready.</li>
      <li><strong>How do I change my cover design?</strong> Open the <strong>Profile</strong> tab to pick your default between <em>Editorial Fine-Liner</em>, <em>Woodcut Press</em>, and <em>Swiss Editorial</em>, or override per book from the <strong>+</strong> Send sheet.</li>
      <li><strong>How do I delete my account?</strong> Open <strong>Profile → Delete Account &amp; Archive</strong> inside the app to permanently erase your account and all stored books.</li>
    </ul>
    """
    return _render_shell(
        title="Support",
        eyebrow="HELP & SETUP",
        heading="SimpleInk Support",
        body_html=body,
        contact_email=contact_email,
    )


def render_terms_html(contact_email: str) -> str:
    safe_email = html.escape(contact_email)
    body = f"""
    <p><strong>Effective Date:</strong> December 5, 2026</p>
    <p>
      By using SimpleInk, you agree to use the service solely for personal, non-commercial reading and
      archiving of content you have the right to access.
    </p>
    <h2>1. Fair Use &amp; Quotas</h2>
    <p>
      Accounts include daily and monthly conversion limits to keep the press fast and reliable for
      everyone. Automated scraping, bulk abuse, or attempting to access internal/private network URLs is
      prohibited.
    </p>
    <h2>2. Content &amp; Availability</h2>
    <p>
      SimpleInk formats articles on a best-effort basis and is provided “as is” without warranty. Some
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
