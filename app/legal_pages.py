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
        f'<a class="btn-secondary" href="{safe_tf}" target="_blank" rel="noopener">Join TestFlight Beta <span aria-hidden="true">↗</span></a>'
        if safe_tf
        else '<a class="btn-secondary" href="/app">Open Web App <span aria-hidden="true">↗</span></a>'
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="color-scheme" content="light dark" />
  <title>SimpleInk — Turn Articles &amp; X Posts into Kindle Books</title>
  <meta name="description" content="Send any web article, X post, note, or screenshot to your Kindle with clean typography and custom monochrome covers." />
  <link rel="icon" type="image/png" href="/static/simpleink-icon.png" />
  <style>
    :root {{
      --bg: #f5f5f7;
      --surface: #ffffff;
      --surface-elevated: rgba(255, 255, 255, 0.78);
      --fill: #f2f2f7;
      --fill-hover: #e8e8ed;
      --label: #1d1d1f;
      --secondary: #6e6e73;
      --tertiary: #8e8e93;
      --hairline: rgba(0, 0, 0, 0.08);
      --hairline-strong: rgba(0, 0, 0, 0.14);
      --primary-bg: #111111;
      --primary-fg: #ffffff;
      --shadow-sm: 0 2px 10px rgba(0, 0, 0, 0.04);
      --shadow-md: 0 12px 36px rgba(0, 0, 0, 0.07);
      --accent-green: #30d158;
      --font-sans: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #000000;
        --surface: #1c1c1e;
        --surface-elevated: rgba(28, 28, 30, 0.78);
        --fill: #2c2c2e;
        --fill-hover: #3a3a3c;
        --label: #f5f5f7;
        --secondary: #98989d;
        --tertiary: #636366;
        --hairline: rgba(255, 255, 255, 0.10);
        --hairline-strong: rgba(255, 255, 255, 0.18);
        --primary-bg: #ffffff;
        --primary-fg: #000000;
        --shadow-sm: 0 2px 12px rgba(0, 0, 0, 0.35);
        --shadow-md: 0 16px 44px rgba(0, 0, 0, 0.55);
      }}
    }}
    * {{ box-sizing: border-box; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--label);
      font-family: var(--font-sans);
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
      -moz-osx-font-smoothing: grayscale;
    }}

    /* Frosted iOS-style sticky navigation bar */
    .nav-shell {{
      position: sticky;
      top: 0;
      z-index: 20;
      background: var(--surface-elevated);
      backdrop-filter: saturate(180%) blur(20px);
      -webkit-backdrop-filter: saturate(180%) blur(20px);
      border-bottom: 1px solid var(--hairline);
    }}
    .wrap {{
      max-width: 980px;
      margin: 0 auto;
      padding: 0 24px;
    }}
    nav.topbar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      height: 62px;
    }}
    .brand {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      text-decoration: none;
      color: var(--label);
    }}
    .brand img {{
      width: 34px;
      height: 34px;
      border-radius: 9px;
      box-shadow: 0 1px 4px rgba(0, 0, 0, 0.12);
    }}
    .brand span {{
      font-size: 18px;
      font-weight: 700;
      letter-spacing: -0.025em;
    }}
    .nav-links {{
      display: flex;
      align-items: center;
      gap: 22px;
      font-size: 14px;
      font-weight: 500;
    }}
    .nav-links a {{
      color: var(--secondary);
      text-decoration: none;
      transition: color 0.15s ease;
    }}
    .nav-links a:hover {{ color: var(--label); }}

    /* Hero */
    .hero {{
      padding: 76px 0 48px;
      text-align: center;
      max-width: 720px;
      margin: 0 auto;
    }}
    .pill {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      font-size: 13px;
      font-weight: 600;
      letter-spacing: -0.01em;
      color: var(--secondary);
      padding: 6px 14px;
      border-radius: 999px;
      background: var(--surface);
      border: 1px solid var(--hairline);
      box-shadow: var(--shadow-sm);
      margin-bottom: 24px;
    }}
    .pill-dot {{
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--accent-green);
      box-shadow: 0 0 0 3px rgba(48, 209, 88, 0.22);
    }}
    h1 {{
      font-size: clamp(38px, 6.2vw, 58px);
      font-weight: 700;
      line-height: 1.06;
      letter-spacing: -0.035em;
      margin: 0 0 18px;
      color: var(--label);
    }}
    .lead {{
      font-size: clamp(17px, 2.2vw, 19px);
      line-height: 1.5;
      letter-spacing: -0.01em;
      color: var(--secondary);
      margin: 0 auto 34px;
      max-width: 560px;
    }}

    /* iOS Grouped Waitlist Card */
    .waitlist-card {{
      background: var(--surface);
      border: 1px solid var(--hairline);
      border-radius: 22px;
      padding: 18px;
      max-width: 540px;
      margin: 0 auto 18px;
      box-shadow: var(--shadow-md);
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
      height: 48px;
      padding: 0 16px;
      font-family: var(--font-sans);
      font-size: 15px;
      border-radius: 13px;
      border: 1px solid var(--hairline);
      background: var(--fill);
      color: var(--label);
      outline: none;
      transition: border-color 0.15s ease, box-shadow 0.15s ease, background 0.15s ease;
    }}
    .waitlist-form input::placeholder {{ color: var(--tertiary); }}
    .waitlist-form input:focus {{
      border-color: var(--hairline-strong);
      background: var(--surface);
      box-shadow: 0 0 0 3px var(--hairline);
    }}
    .btn-primary {{
      height: 48px;
      padding: 0 22px;
      font-family: var(--font-sans);
      font-size: 15px;
      font-weight: 600;
      letter-spacing: -0.01em;
      background: var(--primary-bg);
      color: var(--primary-fg);
      border: none;
      border-radius: 13px;
      cursor: pointer;
      transition: transform 0.12s ease, opacity 0.15s ease;
    }}
    .btn-primary:hover {{ opacity: 0.88; }}
    .btn-primary:active {{ transform: scale(0.98); }}
    .btn-primary:disabled {{ opacity: 0.55; cursor: default; }}

    .btn-secondary {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 10px 18px;
      font-size: 14px;
      font-weight: 600;
      letter-spacing: -0.01em;
      color: var(--label);
      background: var(--surface);
      border: 1px solid var(--hairline);
      border-radius: 999px;
      text-decoration: none;
      box-shadow: var(--shadow-sm);
      margin-top: 8px;
      transition: background 0.15s ease, transform 0.12s ease;
    }}
    .btn-secondary:hover {{ background: var(--fill); }}

    .waitlist-meta {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
      margin-top: 12px;
      padding: 0 2px;
      font-size: 12.5px;
      color: var(--tertiary);
      font-variant-numeric: tabular-nums;
    }}
    #waitlist-status {{
      margin-top: 12px;
      padding: 10px 14px;
      border-radius: 12px;
      background: var(--fill);
      font-size: 13.5px;
      font-weight: 600;
      color: var(--label);
      display: none;
    }}

    /* Demo Video Showcase */
    .video-section {{
      padding: 16px 0 56px;
    }}
    .video-frame {{
      background: var(--surface);
      border: 1px solid var(--hairline);
      border-radius: 26px;
      padding: 12px;
      box-shadow: var(--shadow-md);
    }}
    .video-slot {{
      position: relative;
      width: 100%;
      aspect-ratio: 16 / 9;
      border-radius: 16px;
      background: linear-gradient(145deg, #1c1c1e 0%, #0c0c0d 100%);
      color: #f5f5f7;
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
      max-width: 500px;
    }}
    .play-ring {{
      width: 64px;
      height: 64px;
      border-radius: 50%;
      background: rgba(255, 255, 255, 0.14);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      border: 1px solid rgba(255, 255, 255, 0.22);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      margin-bottom: 18px;
      color: #ffffff;
    }}
    .video-placeholder h3 {{
      font-size: 22px;
      font-weight: 700;
      letter-spacing: -0.025em;
      margin: 0 0 8px;
    }}
    .video-placeholder p {{
      color: rgba(245, 245, 247, 0.72);
      font-size: 15px;
      line-height: 1.5;
      margin: 0;
    }}

    /* Feature Cards Grid */
    .grid-3 {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 16px;
      padding: 4px 0 72px;
    }}
    .feature {{
      background: var(--surface);
      border: 1px solid var(--hairline);
      border-radius: 22px;
      padding: 24px;
      box-shadow: var(--shadow-sm);
    }}
    .feature-icon {{
      width: 40px;
      height: 40px;
      border-radius: 12px;
      background: var(--fill);
      color: var(--label);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      margin-bottom: 16px;
    }}
    .feature h3 {{
      font-size: 18px;
      font-weight: 650;
      letter-spacing: -0.02em;
      margin: 0 0 8px;
      color: var(--label);
    }}
    .feature p {{
      font-size: 14.5px;
      line-height: 1.55;
      color: var(--secondary);
      margin: 0;
    }}

    /* Footer */
    footer {{
      border-top: 1px solid var(--hairline);
      padding: 28px 0 48px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      font-size: 13.5px;
      color: var(--tertiary);
    }}
    footer a {{
      color: var(--secondary);
      text-decoration: none;
    }}
    footer a:hover {{ color: var(--label); }}

    @media (max-width: 600px) {{
      .nav-links {{ gap: 14px; font-size: 13.5px; }}
      .hero {{ padding: 48px 0 36px; }}
      .waitlist-form {{ flex-direction: column; }}
      .btn-primary {{ width: 100%; }}
    }}
  </style>
</head>
<body>
  <div class="nav-shell">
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
          <a href="/app">Web App</a>
        </div>
      </nav>
    </div>
  </div>

  <div class="wrap">
    <section class="hero">
      <div class="pill">
        <span class="pill-dot" aria-hidden="true"></span>
        <span>Developer Beta · First 100 Spots</span>
      </div>
      <h1>Your internet reading, made for Kindle.</h1>
      <p class="lead">
        Share any web article, X post, essay, or screenshot right from your iPhone.
        SimpleInk formats it into a clean EPUB with a custom monochrome cover —
        and delivers it straight to your Kindle.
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
            <div class="play-ring" aria-hidden="true">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor">
                <path d="M8 5.14v13.72a1 1 0 0 0 1.52.85l11.02-6.86a1 1 0 0 0 0-1.7L9.52 4.29A1 1 0 0 0 8 5.14z"/>
              </svg>
            </div>
            <h3>See SimpleInk in 20 seconds</h3>
            <p>
              Tap Share in Safari or X, close immediately while SimpleInk typesets and draws a
              3:4 monochrome cover, and get a notification when it lands on your Kindle.
            </p>
          </div>
        </div>
      </div>
    </section>

    <section class="grid-3">
      <div class="feature">
        <div class="feature-icon" aria-hidden="true">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8"/>
            <polyline points="16 6 12 2 8 6"/>
            <line x1="12" y1="2" x2="12" y2="15"/>
          </svg>
        </div>
        <h3>One-tap iOS Share Sheet</h3>
        <p>Share directly from Safari, X, or Substack. Close the sheet immediately — SimpleInk finishes in the cloud and notifies you the second your book is ready.</p>
      </div>
      <div class="feature">
        <div class="feature-icon" aria-hidden="true">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/>
            <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>
          </svg>
        </div>
        <h3>Custom E-Ink book covers</h3>
        <p>Pick your default from Editorial Fine-Liner, Woodcut Press, or Swiss Editorial. Articles with hero artwork inspire clean 3:4 monochrome covers built for Kindle.</p>
      </div>
      <div class="feature">
        <div class="feature-icon" aria-hidden="true">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <rect x="2" y="4" width="20" height="16" rx="3"/>
            <path d="m22 7-10 6L2 7"/>
          </svg>
        </div>
        <h3>Private Kindle delivery &amp; .epub</h3>
        <p>Every reader gets a pseudonymous sender address for Amazon’s Approved List — or skip email setup and export DRM-free .epub files to Apple Books, Kobo, or Files.</p>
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
  <meta name="color-scheme" content="light dark" />
  <title>{safe_title} — SimpleInk</title>
  <link rel="icon" type="image/png" href="/static/simpleink-icon.png" />
  <style>
    :root {{
      --bg: #f5f5f7;
      --surface: #ffffff;
      --surface-elevated: rgba(255, 255, 255, 0.78);
      --fill: #f2f2f7;
      --label: #1d1d1f;
      --secondary: #6e6e73;
      --tertiary: #8e8e93;
      --hairline: rgba(0, 0, 0, 0.08);
      --shadow-sm: 0 2px 12px rgba(0, 0, 0, 0.04);
      --font-sans: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", system-ui, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --bg: #000000;
        --surface: #1c1c1e;
        --surface-elevated: rgba(28, 28, 30, 0.78);
        --fill: #2c2c2e;
        --label: #f5f5f7;
        --secondary: #98989d;
        --tertiary: #636366;
        --hairline: rgba(255, 255, 255, 0.10);
        --shadow-sm: 0 4px 18px rgba(0, 0, 0, 0.4);
      }}
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 0 0 72px;
      background: var(--bg);
      color: var(--label);
      font-family: var(--font-sans);
      line-height: 1.6;
      -webkit-font-smoothing: antialiased;
      -moz-osx-font-smoothing: grayscale;
    }}
    .nav-shell {{
      position: sticky;
      top: 0;
      z-index: 20;
      background: var(--surface-elevated);
      backdrop-filter: saturate(180%) blur(20px);
      -webkit-backdrop-filter: saturate(180%) blur(20px);
      border-bottom: 1px solid var(--hairline);
    }}
    .nav-inner {{
      max-width: 780px;
      margin: 0 auto;
      padding: 0 24px;
      height: 60px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }}
    .brand {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      text-decoration: none;
      color: var(--label);
    }}
    .brand img {{
      width: 30px;
      height: 30px;
      border-radius: 8px;
    }}
    .brand span {{
      font-size: 17px;
      font-weight: 700;
      letter-spacing: -0.025em;
    }}
    .nav-links {{
      display: flex;
      gap: 18px;
      font-size: 14px;
      font-weight: 500;
    }}
    .nav-links a {{
      color: var(--secondary);
      text-decoration: none;
    }}
    .nav-links a:hover {{ color: var(--label); }}

    main {{
      max-width: 780px;
      margin: 32px auto 0;
      padding: 0 20px;
    }}
    .doc-card {{
      background: var(--surface);
      border: 1px solid var(--hairline);
      border-radius: 22px;
      padding: 36px 32px;
      box-shadow: var(--shadow-sm);
    }}
    header {{
      border-bottom: 1px solid var(--hairline);
      padding-bottom: 20px;
      margin-bottom: 26px;
    }}
    .eyebrow {{
      display: inline-block;
      font-size: 12px;
      font-weight: 600;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--tertiary);
      margin: 0 0 8px;
    }}
    h1 {{
      font-size: 32px;
      font-weight: 700;
      line-height: 1.12;
      margin: 0 0 8px;
      letter-spacing: -0.03em;
    }}
    .updated {{
      font-size: 13.5px;
      color: var(--tertiary);
      margin: 0;
    }}
    h2 {{
      font-size: 19px;
      font-weight: 650;
      letter-spacing: -0.02em;
      margin: 28px 0 10px;
      padding-top: 20px;
      border-top: 1px solid var(--hairline);
      color: var(--label);
    }}
    h2:first-of-type {{
      border-top: none;
      padding-top: 0;
      margin-top: 16px;
    }}
    p, li {{
      font-size: 15px;
      color: var(--secondary);
    }}
    strong {{ color: var(--label); }}
    ul, ol {{ padding-left: 20px; }}
    li {{ margin-bottom: 8px; }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 13px;
      background: var(--fill);
      border-radius: 6px;
      padding: 2px 7px;
      color: var(--label);
    }}
    .callout {{
      background: var(--fill);
      border: 1px solid var(--hairline);
      border-radius: 14px;
      padding: 16px 18px;
      margin: 18px 0;
    }}
    .callout strong {{ color: var(--label); }}
    .doc-card a {{
      color: var(--label);
      text-decoration: underline;
      text-underline-offset: 3px;
    }}
    footer {{
      margin-top: 28px;
      padding: 0 8px;
      display: flex;
      flex-wrap: wrap;
      gap: 16px;
      justify-content: space-between;
      font-size: 13px;
      color: var(--tertiary);
    }}
    footer a {{
      color: var(--secondary);
      text-decoration: none;
    }}
    footer a:hover {{ color: var(--label); }}
    footer nav {{ display: flex; gap: 16px; }}

    @media (max-width: 600px) {{
      .doc-card {{ padding: 24px 20px; border-radius: 18px; }}
    }}
  </style>
</head>
<body>
  <div class="nav-shell">
    <div class="nav-inner">
      <a class="brand" href="/">
        <img src="/static/simpleink-icon.png" alt="SimpleInk" />
        <span>SimpleInk</span>
      </a>
      <nav class="nav-links">
        <a href="/">Home</a>
        <a href="/privacy">Privacy</a>
        <a href="/support">Support</a>
      </nav>
    </div>
  </div>
  <main>
    <article class="doc-card">
      <header>
        <p class="eyebrow">{safe_eyebrow}</p>
        <h1>{safe_heading}</h1>
        <p class="updated">SimpleInk · simpleink.app</p>
      </header>
      {body_html}
    </article>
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
