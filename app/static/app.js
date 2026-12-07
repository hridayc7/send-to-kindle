/* ==========================================================================
   Send to Kindle — Client Controller (Auth, SSE Live Cover Reveal, Archive)
   ========================================================================== */

(() => {
  "use strict";

  const state = {
    authenticated: false,
    googleWebClientId: "",
    googleBtnRendered: false,
    kindleEmail: "",
    coverMode: "sketch",
    attachedFile: null,
    attachedPreviewUrl: null,
    sending: false,
    archiveItems: [],
    activeCategory: "ALL",
    searchQuery: "",
    selectedItem: null,
    timerInterval: null,
    sendStartMs: 0,
  };

  // DOM References
  const $ = (id) => document.getElementById(id);

  const authGate = $("auth-gate");
  const appWorkspace = $("app-workspace");
  const mastheadControls = $("masthead-controls");
  const kindleTargetLabel = $("kindle-target-label");
  const logoutBtn = $("logout-btn");

  const googleSigninContainer = $("google-signin-container");
  const googleConfigNote = $("google-config-note");
  const loginError = $("login-error");

  const sendForm = $("send-form");
  const dropZone = $("drop-zone");
  const smartInput = $("smart-input");
  const imageFileInput = $("image-file-input");
  const attachmentBar = $("attachment-bar");
  const attachmentThumb = $("attachment-thumb");
  const attachmentName = $("attachment-name");
  const clearAttachmentBtn = $("clear-attachment-btn");
  const sendBtn = $("send-btn");
  const sendBtnLabel = $("send-btn-label");
  const sendError = $("send-error");
  const inputModeHint = $("input-mode-hint");

  const liveStage = $("live-stage");
  const liveCoverDraft = $("live-cover-draft");
  const liveCoverImg = $("live-cover-img");
  const draftEyebrow = $("draft-eyebrow");
  const draftTitle = $("draft-title");
  const draftAuthor = $("draft-author");
  const draftSketchStage = $("draft-sketch-stage");
  const draftSketchCaption = $("draft-sketch-caption");
  const draftBadge = $("draft-badge");
  const draftDomain = $("draft-domain");
  const liveStageEyebrow = $("live-stage-eyebrow");
  const liveElapsed = $("live-elapsed");
  const liveHeadline = $("live-headline");
  const liveSketchIdea = $("live-sketch-idea");
  const liveDoneBar = $("live-done-bar");
  const liveDoneMsg = $("live-done-msg");
  const liveDownloadEpub = $("live-download-epub");
  const dismissStageBtn = $("dismiss-stage-btn");

  const archiveCount = $("archive-count");
  const archiveSearch = $("archive-search");
  const categoryBar = $("category-bar");
  const archiveGrid = $("archive-grid");
  const archiveEmpty = $("archive-empty");
  const archiveEmptyTitle = $("archive-empty-title");
  const archiveEmptySub = $("archive-empty-sub");

  const detailModal = $("detail-modal");
  const modalCloseBtn = $("modal-close-btn");
  const modalCoverBox = $("modal-cover-box");
  const modalEyebrow = $("modal-eyebrow");
  const modalTitle = $("modal-title");
  const modalAuthor = $("modal-author");
  const modalDate = $("modal-date");
  const modalSource = $("modal-source");
  const modalEmail = $("modal-email");
  const modalSketchNote = $("modal-sketch-note");
  const modalDownloadEpub = $("modal-download-epub");
  const modalOpenLink = $("modal-open-link");
  const modalResendBtn = $("modal-resend-btn");
  const modalDeleteBtn = $("modal-delete-btn");

  const STEP_ORDER = ["ingesting", "formatting", "sketching", "delivering"];

  // ------------------------------------------------------------------------
  // Utilities
  // ------------------------------------------------------------------------

  function looksLikeUrl(value) {
    const trimmed = value.trim();
    if (!trimmed || /\s/.test(trimmed)) return false;
    return /^https?:\/\/[^\s]+$/i.test(trimmed);
  }

  function formatRelativeDate(isoString) {
    if (!isoString) return "";
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return isoString;
    return date.toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  }

  function formatFullDate(isoString) {
    if (!isoString) return "";
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) return isoString;
    return date.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
    });
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text || "";
    return div.innerHTML;
  }

  function autoResizeTextarea() {
    smartInput.style.height = "auto";
    smartInput.style.height = `${Math.min(smartInput.scrollHeight, 200)}px`;

    const raw = smartInput.value.trim();
    if (state.attachedFile) {
      inputModeHint.textContent = "Image attached · Optional title in box · ⌘↵ to send";
    } else if (looksLikeUrl(raw)) {
      inputModeHint.textContent = "Detected URL · Will fetch, format & send · ⌘↵";
    } else if (raw.length > 0) {
      inputModeHint.textContent = "Detected raw text · Will format as EPUB · ⌘↵";
    } else {
      inputModeHint.textContent = "Auto-detects URL, text, or image · ⌘↵ to send";
    }
  }

  function setError(el, message) {
    if (!message) {
      el.hidden = true;
      el.textContent = "";
    } else {
      el.textContent = message;
      el.hidden = false;
    }
  }

  // ------------------------------------------------------------------------
  // Authentication (Sign in with Google — zero passphrase)
  // ------------------------------------------------------------------------

  async function checkAuthStatus() {
    try {
      const resp = await fetch("/api/auth/status", { credentials: "same-origin" });
      const data = await resp.json();
      state.googleWebClientId = (data.google_web_client_id || "").trim();
      if (data.authenticated) {
        enterWorkspace(data.kindle_email || "");
      } else {
        showAuthGate();
      }
    } catch {
      showAuthGate();
    }
  }

  function renderGoogleSignInButton() {
    if (!googleSigninContainer) return;
    const clientId = state.googleWebClientId;
    if (!clientId) {
      if (googleConfigNote) googleConfigNote.hidden = false;
      return;
    }
    if (googleConfigNote) googleConfigNote.hidden = true;
    if (state.googleBtnRendered) return;

    const tryInit = (attempt = 0) => {
      if (window.google && window.google.accounts && window.google.accounts.id) {
        state.googleBtnRendered = true;
        window.google.accounts.id.initialize({
          client_id: clientId,
          callback: handleGoogleCredentialResponse,
        });
        googleSigninContainer.innerHTML = "";
        const isDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
        window.google.accounts.id.renderButton(googleSigninContainer, {
          theme: isDark ? "filled_black" : "outline",
          size: "large",
          shape: "pill",
          text: "continue_with",
          width: 280,
        });
      } else if (attempt < 25) {
        setTimeout(() => tryInit(attempt + 1), 150);
      } else {
        setError(loginError, "Could not load Google Sign-In. Please refresh and try again.");
      }
    };
    tryInit(0);
  }

  async function handleGoogleCredentialResponse(response) {
    setError(loginError, "");
    const idToken = response && response.credential;
    if (!idToken) {
      setError(loginError, "Google Sign-In did not return a credential.");
      return;
    }
    try {
      const resp = await fetch("/api/auth/google", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ id_token: idToken }),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        setError(loginError, err.detail || "Google sign-in failed.");
        return;
      }
      const data = await resp.json();
      const userKindle = (data.user && data.user.kindle_email) || "";
      enterWorkspace(userKindle);
    } catch {
      setError(loginError, "Could not reach the server. Please try again.");
    }
  }

  function showAuthGate() {
    state.authenticated = false;
    authGate.hidden = false;
    appWorkspace.hidden = true;
    mastheadControls.hidden = true;
    renderGoogleSignInButton();
  }

  function enterWorkspace(kindleEmail) {
    state.authenticated = true;
    state.kindleEmail = kindleEmail;
    authGate.hidden = true;
    appWorkspace.hidden = false;
    mastheadControls.hidden = false;
    kindleTargetLabel.textContent = kindleEmail ? `→ ${kindleEmail}` : "Connected";
    loadArchive();
    setTimeout(() => smartInput.focus(), 40);
  }

  logoutBtn.addEventListener("click", async () => {
    await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin" }).catch(() => {});
    if (window.google && window.google.accounts && window.google.accounts.id) {
      window.google.accounts.id.disableAutoSelect();
    }
    state.archiveItems = [];
    liveStage.hidden = true;
    showAuthGate();
  });

  // ------------------------------------------------------------------------
  // Smart Input, Image Attach & Cover Mode Selector
  // ------------------------------------------------------------------------

  function attachImageFile(file) {
    if (!file || !file.type.startsWith("image/")) return;
    clearAttachedImage();
    state.attachedFile = file;
    state.attachedPreviewUrl = URL.createObjectURL(file);
    attachmentThumb.src = state.attachedPreviewUrl;
    attachmentName.textContent = file.name || "pasted-screenshot.png";
    attachmentBar.hidden = false;
    autoResizeTextarea();
  }

  function clearAttachedImage() {
    if (state.attachedPreviewUrl) {
      URL.revokeObjectURL(state.attachedPreviewUrl);
    }
    state.attachedFile = null;
    state.attachedPreviewUrl = null;
    imageFileInput.value = "";
    attachmentBar.hidden = true;
    autoResizeTextarea();
  }

  imageFileInput.addEventListener("change", () => {
    if (imageFileInput.files && imageFileInput.files[0]) {
      attachImageFile(imageFileInput.files[0]);
    }
  });

  clearAttachmentBtn.addEventListener("click", clearAttachedImage);

  smartInput.addEventListener("input", autoResizeTextarea);

  smartInput.addEventListener("keydown", (evt) => {
    if ((evt.metaKey || evt.ctrlKey) && evt.key === "Enter") {
      evt.preventDefault();
      sendForm.requestSubmit();
    } else if (evt.key === "Enter" && !evt.shiftKey) {
      const val = smartInput.value.trim();
      if (!val.includes("\n") && (looksLikeUrl(val) || state.attachedFile)) {
        evt.preventDefault();
        sendForm.requestSubmit();
      }
    }
  });

  // Paste screenshot directly onto input or page
  document.addEventListener("paste", (evt) => {
    if (!state.authenticated || state.sending) return;
    const items = evt.clipboardData?.items;
    if (!items) return;
    for (const item of items) {
      if (item.type && item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (file) {
          evt.preventDefault();
          attachImageFile(file);
          break;
        }
      }
    }
  });

  // Drag & drop image onto send bar
  ["dragenter", "dragover"].forEach((eventName) => {
    dropZone.addEventListener(eventName, (evt) => {
      evt.preventDefault();
      dropZone.classList.add("drag-over");
    });
  });

  ["dragleave", "drop"].forEach((eventName) => {
    dropZone.addEventListener(eventName, (evt) => {
      evt.preventDefault();
      dropZone.classList.remove("drag-over");
    });
  });

  dropZone.addEventListener("drop", (evt) => {
    const file = evt.dataTransfer?.files?.[0];
    if (file && file.type.startsWith("image/")) {
      attachImageFile(file);
    }
  });

  // Cover style selector
  document.querySelectorAll(".mode-link").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.coverMode = btn.dataset.coverMode || "ai";
      document.querySelectorAll(".mode-link").forEach((b) => {
        const active = b === btn;
        b.classList.toggle("active", active);
        b.setAttribute("aria-pressed", String(active));
      });
    });
  });

  // ------------------------------------------------------------------------
  // Live Sending & Cover Reveal (SSE)
  // ------------------------------------------------------------------------

  function startTimer() {
    stopTimer();
    state.sendStartMs = performance.now();
    liveElapsed.textContent = "0.0s";
    state.timerInterval = setInterval(() => {
      const sec = (performance.now() - state.sendStartMs) / 1000;
      liveElapsed.textContent = `${sec.toFixed(1)}s`;
    }, 100);
  }

  function stopTimer() {
    if (state.timerInterval) {
      clearInterval(state.timerInterval);
      state.timerInterval = null;
    }
  }

  function resetLiveStage() {
    liveStage.hidden = false;
    liveDoneBar.hidden = true;
    liveDownloadEpub.hidden = true;
    liveDownloadEpub.removeAttribute("href");
    liveSketchIdea.hidden = true;
    liveSketchIdea.textContent = "";
    liveStageEyebrow.textContent = "IN THE PRESS";
    liveHeadline.textContent = "Preparing your Kindle edition…";

    // Reset cover preview to drafting skeleton
    liveCoverDraft.hidden = false;
    liveCoverImg.hidden = true;
    liveCoverImg.classList.remove("eink-settle");
    liveCoverImg.removeAttribute("src");
    draftSketchStage.hidden = false;

    draftEyebrow.innerHTML = '<span class="skel-bar skel-eyebrow"></span>';
    draftTitle.innerHTML =
      '<span class="skel-bar skel-title-1"></span><span class="skel-bar skel-title-2"></span>';
    draftAuthor.innerHTML = '<span class="skel-bar skel-author"></span>';
    draftSketchCaption.textContent = "Fetching source…";
    draftBadge.textContent = "EDITION";
    draftDomain.textContent = "send-to-kindle";

    document.querySelectorAll(".stage-step").forEach((el) => {
      el.classList.remove("active", "done");
    });
    setStepDetail("ingesting", "Reading article content");
    setStepDetail("formatting", "Editorial Markdown & typography");
    setStepDetail(
      "sketching",
      state.coverMode === "none"
        ? "Skipped (no cover selected)"
        : state.coverMode === "minimal"
          ? "Minimalist typography layout"
          : "Editorial fine-liner 3:4 cover"
    );
    setStepDetail("delivering", "Sending to your Kindle inbox");
  }

  function setStepDetail(stepName, text) {
    const el = document.querySelector(`[data-step-detail="${stepName}"]`);
    if (el && text) el.textContent = text;
  }

  function setActiveStep(stepName) {
    const targetIdx = STEP_ORDER.indexOf(stepName);
    document.querySelectorAll(".stage-step").forEach((el) => {
      const idx = STEP_ORDER.indexOf(el.dataset.step);
      el.classList.toggle("done", idx >= 0 && idx < targetIdx);
      el.classList.toggle("active", idx === targetIdx);
    });
  }

  function markAllStepsDone() {
    document.querySelectorAll(".stage-step").forEach((el) => {
      el.classList.remove("active");
      el.classList.add("done");
    });
  }

  function handleStreamEvent(eventName, data) {
    if (eventName === "stage") {
      setActiveStep(data.stage);
      if (data.message) {
        liveHeadline.textContent = data.message;
        setStepDetail(data.stage, data.message);
        draftSketchCaption.textContent = data.message;
      }
      if (data.extraction_method) {
        setStepDetail("ingesting", `Extracted via ${data.extraction_method}`);
      }
    } else if (eventName === "metadata") {
      // Populate live 3:4 cover typography immediately while AI illustration sketches!
      draftEyebrow.textContent = `${data.category || "ARTICLE"} · ${data.read_minutes || 1} MIN READ`;
      draftTitle.textContent = data.title || "Untitled";
      draftAuthor.textContent = data.author || "Unknown";
      draftBadge.textContent = data.badge_label || "WEB";
      draftDomain.textContent = data.domain_label || "web";

      if (data.cover_mode === "none") {
        draftSketchStage.hidden = true;
      } else {
        draftSketchCaption.textContent =
          data.cover_mode === "ai"
            ? "Sketching fine-liner ink illustration…"
            : "Composing typography cover…";
      }

      if (data.cover_sketch_idea && data.cover_mode === "ai") {
        liveSketchIdea.textContent = `“${data.cover_sketch_idea}”`;
        liveSketchIdea.hidden = false;
      }

      setActiveStep(data.stage || "sketching");
      liveHeadline.textContent = data.message || "Sketching cover illustration…";
      setStepDetail("formatting", `${data.read_minutes || 1} min read · ${data.category || "ARTICLE"}`);
      if (data.stage === "sketching") {
        setStepDetail("sketching", data.message || "Generating editorial ink illustration…");
      }
    } else if (eventName === "cover") {
      if (data.cover_data_url) {
        liveCoverImg.src = data.cover_data_url;
        liveCoverImg.hidden = false;
        liveCoverImg.classList.remove("eink-settle");
        // Trigger crisp E-Ink settle animation
        void liveCoverImg.offsetWidth;
        liveCoverImg.classList.add("eink-settle");
        liveCoverDraft.hidden = true;
        setStepDetail("sketching", "3:4 cover ready");
      }
      setActiveStep("delivering");
      liveHeadline.textContent = data.message || "Binding EPUB & delivering to Kindle…";
      setStepDetail("delivering", data.message || "Sending via SMTP TLS…");
    } else if (eventName === "done") {
      stopTimer();
      markAllStepsDone();
      liveStageEyebrow.textContent = "EDITION DELIVERED";
      liveHeadline.textContent = data.item?.title || "Delivered to Kindle";
      setStepDetail("delivering", data.message || "Delivered to Kindle");
      liveDoneMsg.textContent = "✓ Delivered to Kindle";
      if (data.item && data.item.has_epub && data.item.epub_url) {
        liveDownloadEpub.href = data.item.epub_url;
        if (data.item.epub_filename) {
          liveDownloadEpub.setAttribute("download", data.item.epub_filename);
        }
        liveDownloadEpub.hidden = false;
      } else {
        liveDownloadEpub.hidden = true;
      }
      liveDoneBar.hidden = false;

      if (data.item) {
        // Prepend smoothly into archive without waiting for another round-trip
        const existingIdx = state.archiveItems.findIndex((x) => x.id === data.item.id);
        if (existingIdx !== -1) state.archiveItems.splice(existingIdx, 1);
        const enriched = { ...data.item };
        if (data.cover_data_url) enriched._localCoverUrl = data.cover_data_url;
        state.archiveItems.unshift(enriched);
        renderArchive();
      }
    } else if (eventName === "error") {
      stopTimer();
      liveStageEyebrow.textContent = "DELIVERY FAILED";
      liveHeadline.textContent = "Could not complete delivery";
      setError(sendError, data.detail || "Something went wrong while sending to Kindle.");
    }
  }

  async function submitSend({ url = null, text = null, file = null, coverMode = null } = {}) {
    if (state.sending) return;
    setError(sendError, "");

    const formData = new FormData();
    if (file) {
      formData.append("image", file, file.name || "screenshot.png");
      if (text) formData.append("title", text);
    } else if (url) {
      formData.append("url", url);
    } else if (text) {
      formData.append("text", text);
    } else {
      return;
    }

    formData.append("cover", coverMode || state.coverMode || "ai");

    state.sending = true;
    sendBtn.disabled = true;
    sendBtnLabel.textContent = "Sending…";
    resetLiveStage();
    startTimer();

    try {
      const resp = await fetch("/api/send-stream", {
        method: "POST",
        credentials: "same-origin",
        body: formData,
      });

      if (resp.status === 401) {
        stopTimer();
        showAuthGate();
        return;
      }

      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `Server returned HTTP ${resp.status}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let currentEvent = "message";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";

        for (const frame of frames) {
          if (!frame.trim()) continue;
          currentEvent = "message";
          const dataLines = [];
          for (const line of frame.split("\n")) {
            if (line.startsWith("event:")) {
              currentEvent = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              dataLines.push(line.slice(5).trim());
            }
          }
          if (dataLines.length > 0) {
            try {
              const payload = JSON.parse(dataLines.join("\n"));
              handleStreamEvent(currentEvent, payload);
            } catch {
              // Ignore malformed partial frame
            }
          }
        }
      }

      // Clear form on successful send
      smartInput.value = "";
      clearAttachedImage();
      autoResizeTextarea();
    } catch (err) {
      stopTimer();
      liveStageEyebrow.textContent = "DELIVERY FAILED";
      setError(sendError, err.message || "Failed to send to Kindle.");
    } finally {
      stopTimer();
      state.sending = false;
      sendBtn.disabled = false;
      sendBtnLabel.textContent = "Send to Kindle";
    }
  }

  sendForm.addEventListener("submit", (evt) => {
    evt.preventDefault();
    const raw = smartInput.value.trim();

    if (state.attachedFile) {
      submitSend({ file: state.attachedFile, text: raw || null });
      return;
    }
    if (!raw) {
      smartInput.focus();
      return;
    }
    if (looksLikeUrl(raw)) {
      submitSend({ url: raw });
    } else {
      submitSend({ text: raw });
    }
  });

  dismissStageBtn.addEventListener("click", () => {
    liveStage.hidden = true;
  });

  // ------------------------------------------------------------------------
  // Archive Gallery & Detail Modal
  // ------------------------------------------------------------------------

  async function loadArchive() {
    try {
      const resp = await fetch("/api/archive?limit=120", { credentials: "same-origin" });
      if (resp.status === 401) {
        showAuthGate();
        return;
      }
      if (!resp.ok) return;
      const data = await resp.json();
      state.archiveItems = Array.isArray(data.items) ? data.items : [];
      renderArchive();
    } catch {
      // Keep UI usable even if archive load fails transiently
    }
  }

  function getFilteredItems() {
    const q = state.searchQuery.trim().toLowerCase();
    return state.archiveItems.filter((item) => {
      if (state.activeCategory !== "ALL") {
        const cat = (item.category || "ARTICLE").toUpperCase();
        if (cat !== state.activeCategory) return false;
      }
      if (q) {
        const haystack = `${item.title || ""} ${item.author || ""} ${item.domain_label || ""}`.toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      return true;
    });
  }

  function buildFallbackCoverHtml(item) {
    return `
      <div class="book-cover-fallback">
        <div>
          <div class="fb-eyebrow">${escapeHtml(item.category || "ARTICLE")} · ${item.read_minutes || 1} MIN</div>
          <div class="fb-title">${escapeHtml(item.title)}</div>
          <div class="fb-author">${escapeHtml(item.author || "Unknown")}</div>
        </div>
        <div class="fb-footer">${escapeHtml(item.domain_label || "kindle")}</div>
      </div>
    `;
  }

  function renderArchive() {
    const total = state.archiveItems.length;
    archiveCount.textContent = total > 0 ? `(${total})` : "";

    const filtered = getFilteredItems();
    archiveGrid.innerHTML = "";

    if (filtered.length === 0) {
      archiveEmpty.hidden = false;
      if (total > 0) {
        archiveEmptyTitle.textContent = "No matching editions.";
        archiveEmptySub.textContent = "Try clearing your search or selecting All categories.";
      } else {
        archiveEmptyTitle.textContent = "Your reading shelf is empty.";
        archiveEmptySub.textContent =
          "Paste any link, X article, text, or screenshot above to print your first Kindle edition.";
      }
      return;
    }

    archiveEmpty.hidden = true;
    const frag = document.createDocumentFragment();

    for (const item of filtered) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "book-card";
      btn.addEventListener("click", () => openDetailModal(item));

      const coverSrc = item._localCoverUrl || item.cover_url;
      const coverHtml = coverSrc
        ? `<img class="book-cover-img" src="${escapeHtml(coverSrc)}" alt="${escapeHtml(item.title)}" loading="lazy" />`
        : buildFallbackCoverHtml(item);

      const dateStr = formatRelativeDate(item.sent_at);
      const metaLine = [item.author, dateStr].filter(Boolean).join(" · ");

      btn.innerHTML = `
        <div class="book-cover-wrap">${coverHtml}</div>
        <div class="book-caption">
          <p class="book-caption-title">${escapeHtml(item.title)}</p>
          <p class="book-caption-meta">${escapeHtml(metaLine)}</p>
        </div>
      `;
      frag.appendChild(btn);
    }

    archiveGrid.appendChild(frag);
  }

  archiveSearch.addEventListener("input", () => {
    state.searchQuery = archiveSearch.value;
    renderArchive();
  });

  categoryBar.addEventListener("click", (evt) => {
    const pill = evt.target.closest(".cat-pill");
    if (!pill) return;
    state.activeCategory = pill.dataset.category || "ALL";
    categoryBar.querySelectorAll(".cat-pill").forEach((el) => {
      el.classList.toggle("active", el === pill);
    });
    renderArchive();
  });

  function openDetailModal(item) {
    state.selectedItem = item;
    const coverSrc = item._localCoverUrl || item.cover_url;
    modalCoverBox.innerHTML = coverSrc
      ? `<img class="book-cover-img" src="${escapeHtml(coverSrc)}" alt="${escapeHtml(item.title)}" />`
      : buildFallbackCoverHtml(item);

    modalEyebrow.textContent = `${item.category || "ARTICLE"} · ${item.read_minutes || 1} MIN READ`;
    modalTitle.textContent = item.title || "Untitled";
    modalAuthor.textContent = item.author || "Unknown";
    modalDate.textContent = formatFullDate(item.sent_at);
    modalSource.textContent = item.source_url || item.domain_label || item.source_type || "Notes";
    modalEmail.textContent = item.kindle_email || state.kindleEmail || "";

    if (item.cover_sketch_idea) {
      modalSketchNote.textContent = `Cover concept: “${item.cover_sketch_idea}”`;
      modalSketchNote.hidden = false;
    } else {
      modalSketchNote.hidden = true;
    }

    if (item.has_epub && item.epub_url) {
      modalDownloadEpub.href = item.epub_url;
      if (item.epub_filename) {
        modalDownloadEpub.setAttribute("download", item.epub_filename);
      }
      modalDownloadEpub.hidden = false;
    } else {
      modalDownloadEpub.hidden = true;
    }

    if (item.source_url) {
      modalOpenLink.href = item.source_url;
      modalOpenLink.hidden = false;
      modalResendBtn.hidden = false;
    } else {
      modalOpenLink.hidden = true;
      modalResendBtn.hidden = true;
    }

    detailModal.hidden = false;
    document.body.style.overflow = "hidden";
    modalCloseBtn.focus();
  }

  function closeDetailModal() {
    detailModal.hidden = true;
    document.body.style.overflow = "";
    state.selectedItem = null;
  }

  modalCloseBtn.addEventListener("click", closeDetailModal);

  detailModal.addEventListener("click", (evt) => {
    if (evt.target === detailModal) closeDetailModal();
  });

  document.addEventListener("keydown", (evt) => {
    if (evt.key === "Escape" && !detailModal.hidden) {
      closeDetailModal();
    }
  });

  modalResendBtn.addEventListener("click", () => {
    const item = state.selectedItem;
    if (!item || !item.source_url) return;
    closeDetailModal();
    window.scrollTo({ top: 0, behavior: "smooth" });
    submitSend({ url: item.source_url, coverMode: state.coverMode });
  });

  modalDeleteBtn.addEventListener("click", async () => {
    const item = state.selectedItem;
    if (!item) return;
    modalDeleteBtn.disabled = true;
    modalDeleteBtn.textContent = "Removing…";
    try {
      const resp = await fetch(`/api/archive/${encodeURIComponent(item.id)}`, {
        method: "DELETE",
        credentials: "same-origin",
      });
      if (resp.ok || resp.status === 404) {
        state.archiveItems = state.archiveItems.filter((x) => x.id !== item.id);
        renderArchive();
        closeDetailModal();
      }
    } finally {
      modalDeleteBtn.disabled = false;
      modalDeleteBtn.textContent = "Remove from Archive";
    }
  });

  // Boot
  checkAuthStatus();
})();
