// Admin UI (#359). Pages only read; every change goes to the admin API
// (/v1/admin) with the session cookie and the X-Admin-UI header, then the
// panel reloads through htmx.
"use strict";

(function () {
  function toast(text, isError) {
    const el = document.getElementById("toast");
    if (!el) return;
    el.textContent = text;
    el.classList.toggle("error", !!isError);
    el.hidden = false;
    clearTimeout(el._timer);
    el._timer = setTimeout(() => { el.hidden = true; }, isError ? 8000 : 4000);
  }

  // Browser logs (#406): script errors, unhandled rejections and requests
  // that got no answer go to POST /admin/logs (the server logs them as
  // admin_ui, like the app's device logs). Batched, capped per page so an
  // error loop can't flood the logs, and never reported about themselves.
  const LOG_MAX_PER_PAGE = 50;
  let logQueue = [];
  let logSent = 0;
  let logTimer = null;

  function report(message) {
    if (logSent + logQueue.length >= LOG_MAX_PER_PAGE) return;
    logQueue.push(new Date().toISOString() + " " + location.pathname + location.search + " " + message);
    if (!logTimer) logTimer = setTimeout(flushLogs, 2000);
  }

  function flushLogs() {
    clearTimeout(logTimer);
    logTimer = null;
    if (!logQueue.length) return;
    const lines = logQueue;
    logQueue = [];
    logSent += lines.length;
    // keepalive: the batch still goes out when the page is being left.
    fetch("/admin/logs", {
      method: "POST", credentials: "same-origin", keepalive: true,
      headers: { "X-Admin-UI": "1", "X-Level": "ERROR", "Content-Type": "application/json" },
      body: JSON.stringify(lines),
    }).catch(() => { /* nowhere left to report it */ });
  }

  window.addEventListener("error", (event) => {
    const where = event.filename ? " (" + event.filename + ":" + event.lineno + ":" + event.colno + ")" : "";
    const stack = event.error && event.error.stack ? "\n" + event.error.stack : "";
    report("error: " + event.message + where + stack);
  });
  window.addEventListener("unhandledrejection", (event) => {
    const r = event.reason;
    report("unhandled rejection: " + (r && r.stack ? r.stack : String(r)));
  });
  // htmx couldn't reach the service (an answer, even an error, is in the server's own log).
  document.addEventListener("htmx:sendError", (event) => {
    const cfg = event.detail && event.detail.requestConfig;
    report("htmx request failed: " + (cfg ? cfg.verb.toUpperCase() + " " + cfg.path : "(unknown)"));
  });
  window.addEventListener("pagehide", flushLogs);

  // Calls the admin API; returns the JSON body or throws an Error with the
  // API's message. A lapsed session goes back to the sign-in page.
  // A string body with a contentType is sent as is (the YAML editor, #391).
  async function api(method, path, body, contentType) {
    const init = { method, headers: { "X-Admin-UI": "1" }, credentials: "same-origin" };
    if (body instanceof FormData) {
      init.body = body;  // a file upload: the browser sets the multipart Content-Type
    } else if (body !== undefined) {
      init.headers["Content-Type"] = contentType || "application/json";
      init.body = contentType ? body : JSON.stringify(body);
    }
    let resp;
    try {
      resp = await fetch(path, init);
    } catch (err) {
      report("request failed: " + method + " " + path + ": " + err.message);
      throw new Error("Can't reach the sprite service: " + err.message);
    }
    let data = null;
    try { data = await resp.json(); } catch (_) { /* not JSON */ }
    if (resp.status === 401 || resp.status === 403) {
      window.location = "/admin/login?next=" + encodeURIComponent(location.pathname + location.search);
      throw new Error("Signed out");
    }
    if (!resp.ok) {
      const detail = data && data.detail;
      throw new Error(typeof detail === "string" ? detail : "HTTP " + resp.status);
    }
    return data;
  }

  function panel() { return document.getElementById("panel"); }

  function reloadPanel() {
    const p = panel();
    if (p && window.htmx) {
      return htmx.ajax("GET", p.dataset.reload, { target: "#panel", swap: "outerHTML" });
    }
    location.reload();
  }

  function flushNote(data) {
    return data && data.cache_flush ? " The API's cache: " + data.cache_flush + "." : "";
  }

  function pinsPath(field, gen, key) {
    // An item's or misc entry's page (#419) names its pins' API path.
    const pinsApi = !key && panel() && panel().dataset.pinsApi;
    if (pinsApi) return pinsApi + "/" + encodeURIComponent(field);
    key = encodeURIComponent(key || panel().dataset.key);
    return "/v1/admin/pokemon/" + key + "/pins/" + encodeURIComponent(field) + (gen ? "?gen=" + gen : "");
  }

  // ── Preview changes (#391): before a preference change is saved, list
  // every Pokémon/form whose image it changes, before → after. Resolves
  // true when the admin clicks Save, false on Cancel; rejects (dialog
  // closed) when the change can't be previewed, e.g. YAML that doesn't parse.
  const PREVIEW_SHOWN = 24;  // per field, until "Show all"

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === "text") node.textContent = v; else node.setAttribute(k, v);
    }
    node.append(...children.filter(Boolean));
    return node;
  }

  function frame(url, alt, pixel) {
    return el("div", { class: "frame small" + (pixel ? " pixel" : "") },
      url ? el("img", { src: url, alt, loading: "lazy" }) : el("span", { class: "none", text: "none" }));
  }

  // The admin page of a Pokémon/form, item or misc entry (#419).
  function pageOf(domain, key) {
    if (domain === "item") return "/admin/items/" + encodeURIComponent(key);
    if (domain === "misc") return "/admin/misc/" + key.split("/").map(encodeURIComponent).join("/");
    return "/admin/pokemon/" + encodeURIComponent(key);
  }

  function previewItem(item, pixel, domain) {
    return el("div", { class: "pitem" },
      el("div", { class: "pname" }, el("a", { href: pageOf(domain, item.key), text: item.label,
        target: "_blank", rel: "noopener" }), el("span", { class: "muted small", text: " " + item.gens })),
      el("div", { class: "pimgs" }, frame(item.before, item.label + " before", pixel),
        el("span", { class: "arrow", "aria-hidden": "true", text: "→" }), frame(item.after, item.label + " after", pixel)));
  }

  function renderPreview(body, result) {
    body.replaceChildren();
    result.fields.forEach((group, i) => {
      const grid = el("div", { class: "pgrid" });
      const n = group.items.length;
      // Battle sprites, box icons and item icons are pixel art.
      const domain = group.domain || "pokemon";
      const pixel = domain === "item" || (domain === "pokemon" && /^(game_front|icon)/.test(group.field));
      group.items.slice(0, PREVIEW_SHOWN).forEach((item) => grid.append(previewItem(item, pixel, domain)));
      const details = el("details", i < 3 ? { open: "" } : {},
        el("summary", {}, el("code", { text: domain === "pokemon" ? group.field : domain + " " + group.field }),
          el("span", { class: "muted", text: " — " + n + (n === 1 ? " image changes" : " images change") })), grid);
      if (n > PREVIEW_SHOWN) {
        const more = el("button", { type: "button", class: "small", text: "Show all " + n });
        more.addEventListener("click", () => {
          group.items.slice(PREVIEW_SHOWN).forEach((item) => grid.append(previewItem(item, pixel, domain)));
          more.remove();
        });
        details.append(more);
      }
      body.append(details);
    });
  }

  function confirmWithPreview(change) {
    const dialog = document.getElementById("preview-dialog");
    if (!dialog) return Promise.resolve(true);
    const summary = document.getElementById("preview-summary");
    const body = document.getElementById("preview-body");
    const apply = document.getElementById("preview-apply");
    const cancel = document.getElementById("preview-cancel");
    summary.textContent = "Working out which images change…";
    summary.classList.remove("error");
    body.replaceChildren();
    apply.disabled = true;
    dialog.showModal();
    return new Promise((resolve, reject) => {
      let done = false;
      const finish = (ok, err) => {
        if (done) return;
        done = true;
        apply.removeEventListener("click", onApply);
        cancel.removeEventListener("click", onCancel);
        dialog.removeEventListener("close", onCancel);
        if (dialog.open) dialog.close();
        if (err) reject(err); else resolve(ok);
      };
      const onApply = () => finish(true);
      const onCancel = () => finish(false);
      apply.addEventListener("click", onApply);
      cancel.addEventListener("click", onCancel);
      dialog.addEventListener("close", onCancel);
      api("POST", "/v1/admin/preferences/preview", change).then((result) => {
        if (done) return;
        const domains = new Set(result.fields.map((g) => g.domain || "pokemon"));
        const one = domains.size === 1 ? [...domains][0] : "";
        const noun = { pokemon: ["Pokémon or form", "Pokémon and forms"], item: ["item", "items"],
                       misc: ["misc entry", "misc entries"] }[one] || ["entry", "entries"];
        summary.textContent = result.total
          ? result.total + (result.total === 1 ? " image" : " images") + " change, for " + result.keys + " " +
            (result.keys === 1 ? noun[0] : noun[1]) + ". Nothing is saved until you click Save."
          : "No image changes: the app shows the same files either way.";
        renderPreview(body, result);
        apply.disabled = false;
      }).catch((err) => finish(false, err));
    });
  }

  window.spriteAdmin = { api, toast, reloadPanel, flushNote, confirmWithPreview };

  // ── pin dialog ──
  let pending = null;

  document.addEventListener("click", async (event) => {
    const thumb = event.target.closest("button.thumb[data-path]");
    if (thumb && panel()) {
      const dialog = document.getElementById("pin-dialog");
      pending = { field: thumb.dataset.field, source: thumb.dataset.source, path: thumb.dataset.path };
      document.getElementById("pin-img").src = thumb.dataset.url;
      document.getElementById("pin-img").className = thumb.classList.contains("pixel") ? "pixel" : "";
      document.getElementById("pin-file").textContent = pending.source + "/" + pending.path;
      // An item's or misc entry's dialog (#419) has no field to name: its one field is sprite.
      const fieldName = document.getElementById("pin-field");
      if (fieldName) fieldName.textContent = pending.field;
      document.getElementById("pin-error").hidden = true;
      const form = document.getElementById("pin-form");
      form.elements.note.value = "";
      const everyGen = form.querySelector('input[name="gen"][value="0"]');
      if (everyGen) everyGen.checked = true;  // item and misc pins have no gen
      dialog.showModal();
      return;
    }
    const unpin = event.target.closest("button.unpin");
    if (unpin) {
      unpin.disabled = true;
      try {
        const gen = Number(unpin.dataset.gen) || 0;
        // An item or misc pin carries its API path (#419).
        const path = unpin.dataset.api || pinsPath(unpin.dataset.field, gen, unpin.dataset.key);
        const data = await api("DELETE", path);
        const what = unpin.dataset.api ? unpin.dataset.label || "it"
          : (unpin.dataset.key ? unpin.dataset.key + " " : "") + unpin.dataset.field;
        toast("Unpinned " + what + "." + flushNote(data));
        await reloadPanel();
      } catch (err) {
        toast("Couldn't unpin: " + err.message, true);
        unpin.disabled = false;
      }
    }
  });

  // List filters: a changed select or checkbox applies at once.
  document.addEventListener("change", (event) => {
    if (event.target.matches("[data-autosubmit]")) event.target.form.requestSubmit();
  });

  document.addEventListener("submit", async (event) => {
    if (event.target.id !== "pin-form") return;
    const form = event.target;
    if (event.submitter && event.submitter.value === "cancel") return; // closes the dialog
    event.preventDefault();
    if (!pending) return;
    const save = document.getElementById("pin-save");
    const error = document.getElementById("pin-error");
    const gen = form.elements.gen ? Number(form.elements.gen.value) || 0 : 0;
    save.disabled = true;
    try {
      const data = await api("PUT", pinsPath(pending.field, gen),
        { source: pending.source, path: pending.path, note: form.elements.note.value.trim() });
      document.getElementById("pin-dialog").close();
      toast("Pinned " + (panel().dataset.pinsApi ? "it" : pending.field) + (gen ? " for gen " + gen : "") + "." + flushNote(data));
      await reloadPanel();
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
    } finally {
      save.disabled = false;
    }
  });
})();

// ── Defaults page: pick a source/style per field, or reset it ──
(function () {
  const { api, toast, reloadPanel, flushNote, confirmWithPreview } = window.spriteAdmin;
  const rulePath = (field, tab) =>
    "/v1/admin/preferences/rules/" + encodeURIComponent(field) + "/" + encodeURIComponent(tab);

  document.addEventListener("click", async (event) => {
    const close = event.target.closest("button.close-options");
    if (close) {  // Cancel: close the options without picking anything
      close.closest(".options").replaceChildren();
      return;
    }
    const pick = event.target.closest("button.pick-option");
    const reset = event.target.closest("button.reset-pick");
    const button = pick || reset;
    if (!button) return;
    const { field, tab } = button.dataset;
    const cands = button.dataset.body ? JSON.parse(button.dataset.body) : null;
    // An item or misc row (#419) names its API path and preview rule.
    const path = button.dataset.api || rulePath(field, tab);
    const rule = button.dataset.rule ? JSON.parse(button.dataset.rule) : { target: field, scope: tab };
    const what = button.dataset.what || field;
    try {
      if (!(await confirmWithPreview({ rule: { ...rule, cands } }))) return;
    } catch (err) {
      toast("Can't preview this change: " + err.message, true);
      return;
    }
    button.disabled = true;
    try {
      const data = cands ? await api("PUT", path, cands) : await api("DELETE", path);
      toast((pick ? "Picked " : "Reset ") + what + "." + flushNote(data));
      await reloadPanel();
    } catch (err) {
      toast((pick ? "Couldn't pick: " : "Couldn't reset: ") + err.message, true);
      button.disabled = false;
    }
  });
})();

// ── Advanced rule editor ──
(function () {
  const root = document.getElementById("rule-editor");
  if (!root) return;
  const { api, toast } = window.spriteAdmin;
  const list = document.getElementById("cand-list");
  const template = document.getElementById("cand-template");
  const errorBox = document.getElementById("rule-error");
  const data = JSON.parse(document.getElementById("rule-data").textContent);
  // An item or misc list (#419) names its path; else a Pokémon's own list
  // (#391) or a global one.
  const path = root.dataset.api || ((root.dataset.key
    ? "/v1/admin/pokemon/" + encodeURIComponent(root.dataset.key) + "/rules/"
    : "/v1/admin/preferences/rules/") +
    encodeURIComponent(root.dataset.target) + "/" + encodeURIComponent(root.dataset.scope));
  const NONE = "(none)";
  // Item and misc candidates have fewer settings: a missing input reads as
  // empty, and a value it can't show (a kind or game from YAML) is kept.
  const BLANK = { value: "", checked: false };

  function field(li, k) { return li.querySelector('[data-k="' + k + '"]') || { ...BLANK }; }

  function showMode(li) {
    const mode = field(li, "mode").value;
    li.querySelectorAll(".m-source, .m-use").forEach((el) => { el.hidden = true; });
    li.querySelectorAll(mode === "source" ? ".m-source" : mode === "use" ? ".m-use" : ".none").forEach((el) => {
      el.hidden = false;
    });
  }

  function add(c) {
    const li = template.content.firstElementChild.cloneNode(true);
    const mode = c.use ? "use" : c.same_as ? "same_as" : "source";
    field(li, "mode").value = mode;
    if (c.source) field(li, "source").value = c.source;
    field(li, "kind").value = c.kind || "";
    field(li, "gen").value = c.gen ? String(c.gen) : "";
    field(li, "game").value = c.game === undefined ? "" : (c.game === "" ? NONE : c.game);
    field(li, "style").value = c.style === undefined ? "" : (c.style === "" ? NONE : c.style);
    if (c.use) field(li, "use").value = c.use;
    field(li, "for").value = c.for || "";
    field(li, "of").value = c.of || "";
    field(li, "distinct").checked = !!c.distinct;
    field(li, "authoritative").checked = !!c.authoritative;
    li._kept = {};
    for (const k of ["kind", "game"]) {
      if (c[k] !== undefined && !li.querySelector('[data-k="' + k + '"]')) li._kept[k] = c[k];
    }
    list.appendChild(li);
    showMode(li);
    number();
  }

  function number() {
    list.querySelectorAll(".cand-no").forEach((el, i) => { el.textContent = String(i + 1) + "."; });
  }

  function read(li) {
    const mode = field(li, "mode").value;
    if (mode === "use") return { use: field(li, "use").value };
    if (mode === "same_as") return { same_as: "non-totem" };
    const out = { source: field(li, "source").value, ...(li._kept || {}) };
    const kind = field(li, "kind").value;
    if (kind) out.kind = kind;
    const gen = field(li, "gen").value;
    if (gen) out.gen = Number(gen);
    for (const k of ["game", "style"]) {
      const v = field(li, k).value.trim();
      if (v) out[k] = v === NONE ? "" : v;
    }
    if (field(li, "for").value) out.for = field(li, "for").value;
    if (field(li, "of").value) out.of = field(li, "of").value;
    if (field(li, "distinct").checked) out.distinct = true;
    if (field(li, "authoritative").checked) out.authoritative = true;
    return out;
  }

  (data.cands || []).forEach(add);

  root.addEventListener("change", (event) => {
    if (event.target.matches('[data-k="mode"]')) showMode(event.target.closest("li"));
  });

  root.addEventListener("click", async (event) => {
    const li = event.target.closest("li.cand");
    if (event.target.closest(".move-up") && li.previousElementSibling) {
      list.insertBefore(li, li.previousElementSibling); number();
    } else if (event.target.closest(".move-down") && li.nextElementSibling) {
      list.insertBefore(li.nextElementSibling, li); number();
    } else if (event.target.closest(".remove-cand")) {
      li.remove(); number();
    } else if (event.target.id === "add-cand") {
      add({ source: "" });
    } else if (event.target.id === "save-rule") {
      await send("PUT", [...list.children].map(read), "Saved");
    } else if (event.target.id === "restore-rule") {
      await send("PUT", data.seeded, "Restored preferences.yaml’s rule");
    } else if (event.target.id === "delete-rule") {
      await send("DELETE", undefined, "Deleted");
    }
  });

  async function send(method, body, done) {
    errorBox.hidden = true;
    const change = { rule: { key: root.dataset.key || null, target: root.dataset.target, scope: root.dataset.scope,
                             cands: method === "DELETE" ? null : body } };
    if (root.dataset.domain) change.rule.domain = root.dataset.domain;
    try {
      if (!(await window.spriteAdmin.confirmWithPreview(change))) return;
      const result = await api(method, path, body);
      toast(done + "." + window.spriteAdmin.flushNote(result));
      // A deleted own rule goes back to its page.
      const back = method !== "DELETE" ? null : root.dataset.back ||
        (root.dataset.key ? "/admin/pokemon/" + encodeURIComponent(root.dataset.key) + "#rules" : null);
      setTimeout(() => { if (back) location.href = back; else location.reload(); }, 600);
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.hidden = false;
    }
  }

  // Drag to reorder (the arrows do the same from the keyboard).
  let dragged = null;
  // Only the handle starts a drag, so text in the inputs stays selectable.
  list.addEventListener("mousedown", (e) => {
    const handle = e.target.closest(".handle");
    if (handle) handle.closest("li.cand").draggable = true;
  });
  list.addEventListener("dragstart", (e) => {
    dragged = e.target.closest("li.cand");
    if (dragged) dragged.classList.add("dragging");
  });
  list.addEventListener("dragend", () => {
    if (dragged) { dragged.classList.remove("dragging"); dragged.draggable = false; }
    dragged = null; number();
  });
  list.addEventListener("dragover", (e) => {
    if (!dragged) return;
    e.preventDefault();
    const after = [...list.querySelectorAll("li.cand:not(.dragging)")].find((li) => {
      const box = li.getBoundingClientRect();
      return e.clientY < box.top + box.height / 2;
    });
    list.insertBefore(dragged, after || null);
  });
})();

// ── Unmatched queue: assign a file to Pokémon, ignore it, or undo either ──
(function () {
  const { api, toast, reloadPanel, flushNote } = window.spriteAdmin;
  const fileQuery = (row) =>
    "?source=" + encodeURIComponent(row.dataset.source) + "&path=" + encodeURIComponent(row.dataset.path);
  const keysOf = (text) => text.split(/[\s,]+/).map((k) => k.trim()).filter(Boolean);

  async function act(row, button, call, done) {
    button.disabled = true;
    try {
      const data = await call();
      toast(done + flushNote(data));
      await reloadPanel();
    } catch (err) {
      toast("Couldn't change " + row.dataset.path + ": " + err.message, true);
      button.disabled = false;
    }
  }

  document.addEventListener("submit", (event) => {
    const form = event.target.closest("form.assign-form");
    if (!form) return;
    event.preventDefault();
    const row = form.closest("tr[data-path]");
    const keys = keysOf(form.elements.keys.value);
    if (!keys.length) { toast("Type a name first.", true); return; }
    act(row, event.submitter || form.querySelector("button[type=submit]"),
      () => api("PUT", "/v1/admin/files/keys" + fileQuery(row), { keys }),
      "Assigned " + row.dataset.path + " to " + keys.join(", ") + ".");
  });

  document.addEventListener("click", (event) => {
    const button = event.target.closest("button.ignore, button.unignore, button.unassign");
    if (!button) return;
    const row = button.closest("tr[data-path]");
    if (button.classList.contains("ignore")) {
      act(row, button, () => api("PUT", "/v1/admin/files/ignored" + fileQuery(row), {}),
        "Ignored " + row.dataset.path + ".");
    } else if (button.classList.contains("unignore")) {
      act(row, button, () => api("DELETE", "/v1/admin/files/ignored" + fileQuery(row)),
        "Put " + row.dataset.path + " back in the queue.");
    } else {
      act(row, button, () => api("PUT", "/v1/admin/files/keys" + fileQuery(row), { keys: [] }),
        "Removed " + row.dataset.path + "'s keys.");
    }
  });
})();

// ── Imports: start one, then follow it (the job panel polls itself) ──
(function () {
  const { api, toast } = window.spriteAdmin;
  document.addEventListener("click", async (event) => {
    const button = event.target.closest("button.start-import");
    if (!button) return;
    const { source, force } = button.dataset;
    const what = source === "all" ? "every source" : source;
    if (force && !confirm("Force re-import " + what + "? It downloads and publishes again even if nothing changed.")) return;
    document.querySelectorAll("button.start-import").forEach((b) => { b.disabled = true; });
    try {
      await api("POST", "/v1/admin/import/" + encodeURIComponent(source) + (force ? "?force=true" : ""));
      toast("Import started: " + what + ".");
    } catch (err) {
      toast("Couldn't start the import: " + err.message, true);
    }
    await htmx.ajax("GET", "/admin/imports/job", { target: "#job", swap: "outerHTML" });
  });

  // When a running job ends, reload so the revisions and counts are current
  // (the finished job and its log stay in the panel).
  const job = () => document.getElementById("job");
  let wasRunning = !!(job() && job().hasAttribute("data-running"));
  document.addEventListener("htmx:afterSettle", () => {
    const el = job();
    if (!el) return;
    const running = el.hasAttribute("data-running");
    document.querySelectorAll("button.start-import").forEach((b) => { b.disabled = running; });
    if (wasRunning && !running) setTimeout(() => location.reload(), 1500);
    wasRunning = running;
  });
  if (wasRunning) document.querySelectorAll("button.start-import").forEach((b) => { b.disabled = true; });
})();

// ── Preferences: every rule and pin as YAML (#391) ──
(function () {
  const root = document.getElementById("prefs-editor");
  if (!root) return;
  const { api, toast, flushNote, confirmWithPreview } = window.spriteAdmin;
  const text = document.getElementById("prefs-yaml");
  const errorBox = document.getElementById("prefs-error");
  const warningList = document.getElementById("prefs-warnings");
  let saved = JSON.parse(document.getElementById("prefs-saved").textContent);

  function showWarnings(warnings) {
    warningList.replaceChildren(...(warnings || []).map((w) => {
      const li = document.createElement("li");
      li.textContent = w;
      return li;
    }));
    warningList.hidden = !warningList.children.length;
  }

  // Leaving with unsaved edits asks first.
  window.addEventListener("beforeunload", (e) => {
    if (text.value !== saved) { e.preventDefault(); e.returnValue = ""; }
  });

  root.addEventListener("click", async (event) => {
    const id = event.target.id;
    if (id === "save-prefs") {
      errorBox.hidden = true;
      // A document that doesn't parse can't be previewed: the parser's
      // message shows here and nothing is saved.
      try {
        if (!(await confirmWithPreview({ yaml: text.value }))) return;
      } catch (err) {
        errorBox.textContent = err.message;
        errorBox.hidden = false;
        return;
      }
      event.target.disabled = true;
      try {
        const data = await api("PUT", "/v1/admin/preferences/export", text.value, "application/yaml");
        saved = text.value;
        showWarnings(data.warnings);
        toast("Saved." + (data.warnings && data.warnings.length ? " Some entries do nothing: see below." : "") + flushNote(data));
      } catch (err) {
        errorBox.textContent = err.message;
        errorBox.hidden = false;
      } finally {
        event.target.disabled = false;
      }
    } else if (id === "download-prefs") {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([text.value], { type: "application/yaml" }));
      link.download = "preferences.yaml";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } else if (id === "revert-prefs") {
      text.value = saved;
      errorBox.hidden = true;
    } else if (id === "restore-prefs") {
      if (!confirm("Replace every preference with the repo's preferences.yaml? Your own rules and pins are lost (download them first to keep a copy).")) return;
      try {
        if (!(await confirmWithPreview({ reset: true }))) return;
      } catch (err) {
        toast("Can't preview the restore: " + err.message, true);
        return;
      }
      try {
        const data = await api("POST", "/v1/admin/preferences/reset");
        toast("Restored preferences.yaml." + flushNote(data));
        saved = text.value;  // no unsaved-changes prompt on the reload
        setTimeout(() => location.reload(), 600);
      } catch (err) {
        toast("Couldn't restore: " + err.message, true);
      }
    }
  });
})();

// ── Custom art (#392): upload, credits, delete ──
(function () {
  const { api, toast, reloadPanel, flushNote } = window.spriteAdmin;
  const dialog = document.getElementById("upload-dialog");

  // "Upload your own…" on a Pokémon's field: the dialog, prefilled.
  document.addEventListener("click", (event) => {
    const open = event.target.closest("button.upload-custom");
    if (open && dialog) {
      const form = dialog.querySelector("form");
      form.reset();
      form.elements.kind.value = open.dataset.kind || "";
      form.elements.shiny.value = open.dataset.shiny === "1" ? "true" : "false";
      form.elements.female.value = open.dataset.female === "1" ? "true" : "false";
      form.elements.pin_field.value = open.dataset.field;
      document.getElementById("upload-for").textContent = open.dataset.field;
      form.querySelector('[data-role="error"]').hidden = true;
      dialog.showModal();
      return;
    }
    if (event.target.closest("button.close-upload") && dialog) dialog.close();
  });

  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("form.custom-upload");
    if (!form) return;
    event.preventDefault();
    const error = form.querySelector('[data-role="error"]');
    const button = form.querySelector('button[type="submit"]');
    const data = new FormData(form);
    // Checkboxes and the prefilled hidden fields → the API's booleans.
    for (const name of ["shiny", "female"]) {
      const input = form.elements[name];
      data.set(name, input.type === "checkbox" ? String(input.checked) : (input.value || "false"));
    }
    const pin = form.elements.pin && form.elements.pin.checked;
    data.delete("pin");
    const domain = data.get("domain") || "pokemon";
    if (domain !== "pokemon") {
      // An item or misc file (#419): one field, sprite; no kind or gen.
      for (const name of ["kind", "gen", "pin_gen", "shiny", "female"]) data.delete(name);
      if (pin) data.set("pin_field", "sprite"); else data.delete("pin_field");
    } else if (!form.elements.pin_field) {
      // The Custom art tab: the field follows from the kind and variant.
      const prefix = { artwork: "official_artwork", home: "home", battle_front: "game_front", icon: "icon" }[data.get("kind")];
      if (pin) data.set("pin_field", prefix + (data.get("female") === "true" ? "_female" : "") +
                                     (data.get("shiny") === "true" ? "_shiny" : ""));
      if (pin && data.get("gen")) data.set("pin_gen", data.get("gen"));
    } else if (!pin) {
      data.delete("pin_field");
    }
    if (!data.get("gen")) data.delete("gen");
    error.hidden = true;
    button.disabled = true;
    button.textContent = "Uploading and indexing…";
    try {
      const result = await api("POST", "/v1/admin/custom", data);
      if (dialog && dialog.open) dialog.close();
      toast("Uploaded " + result.path + (result.pinned ? " and pinned it to " + result.pinned : "") + "." + flushNote(result));
      form.reset();
      await reloadPanel();
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
    } finally {
      button.disabled = false;
      button.textContent = "Upload";
    }
  });

  // The Custom art tab's form (#419): a Pokémon's art has a kind, variant
  // and gen; an item's or misc entry's has an optional label instead.
  const KEY_HINTS = { pokemon: ["Pokémon or form", "unown"], item: ["Item", "leftovers"],
                      misc: ["Misc entry (category/name)", "ribbon/champion-ribbon"] };
  document.addEventListener("change", (event) => {
    const select = event.target.closest("select.upload-domain");
    if (!select) return;
    const form = select.form;
    const pokemon = select.value === "pokemon";
    form.querySelectorAll(".pokemon-only").forEach((el) => { el.hidden = !pokemon; });
    form.querySelectorAll(".domain-only").forEach((el) => {
      el.hidden = pokemon;
      el.querySelectorAll("input").forEach((input) => { input.disabled = pokemon; });
    });
    const [label, example] = KEY_HINTS[select.value];
    form.querySelector(".key-label").textContent = label;
    form.elements.key.placeholder = example;
  });

  document.addEventListener("submit", async (event) => {
    const form = event.target.closest("form.credit-form");
    if (!form) return;
    event.preventDefault();
    const body = Object.fromEntries(["artist", "link", "note"].map((k) => [k, form.elements[k].value.trim()]));
    try {
      await api("PUT", "/v1/admin/custom/credit?path=" + encodeURIComponent(form.dataset.path), body);
      toast("Saved the credit.");
      await reloadPanel();
    } catch (err) {
      toast("Couldn't save the credit: " + err.message, true);
    }
  });

  document.addEventListener("click", async (event) => {
    const button = event.target.closest("button.delete-custom");
    if (!button) return;
    const pins = Number(button.dataset.pins) || 0;
    const what = button.dataset.path;
    if (!confirm("Delete custom/" + what + "?" + (pins ? " It's pinned in " + pins + (pins === 1 ? " place" : " places") +
      "; those pins are removed and the defaults apply again." : ""))) return;
    button.disabled = true;
    try {
      const result = await api("DELETE", "/v1/admin/custom?path=" + encodeURIComponent(what));
      toast("Deleted " + what + "." + flushNote(result));
      await reloadPanel();
    } catch (err) {
      toast("Couldn't delete: " + err.message, true);
      button.disabled = false;
    }
  });
})();
