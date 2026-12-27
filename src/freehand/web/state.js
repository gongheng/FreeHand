// Mirror browser preferences to the authenticated local service. A new HTTP port is not a new person.
(() => {
  const nativeGet = Storage.prototype.getItem, nativeSet = Storage.prototype.setItem;
  const nativeRemove = Storage.prototype.removeItem;
  const known = (key) => key.startsWith("freehand.") || ["folded", "next", "noside"].includes(key);
  const dictionary = new Set(["freehand.drafts", "freehand.draftImages", "freehand.draftFiles", "freehand.seen"]);
  const saved = window.freehandSavedState || {};
  const values = { ...saved };
  let pending = {}, timer = 0, flight = null, sending = null, lastError = "", seq = 0;
  const client = crypto.randomUUID();
  const returns = new Map();  // return ID -> session, retained across failed draft saves
  const imported = new Set(), received = new Set();
  const report = () => window.dispatchEvent(new CustomEvent("freehand-storage", { detail: lastError }));
  const enqueue = (key, value, old) => {
    if (!known(key) || old === value) return;
    if (dictionary.has(key)) {
      try {
        const before = JSON.parse(old || "{}"), after = JSON.parse(value || "{}");
        const delta = pending[key] || {};
        for (const name of new Set([...Object.keys(before), ...Object.keys(after)])) {
          if (JSON.stringify(before[name]) !== JSON.stringify(after[name])) delta[name] = after[name] ?? null;
        }
        if (!Object.keys(delta).length) return;
        pending[key] = delta;
      } catch { pending[key] = value; }
    } else pending[key] = value;
    window.freehandDesktop?.saveUIState?.({ [key]: pending[key] }).catch(() => {
      lastError = "Desktop recovery backup could not be saved. Check disk space."; report();
    });
    clearTimeout(timer);
    timer = setTimeout(() => flush(), 150);
  };
  const merge = (older, newer) => {
    const result = { ...older };
    for (const [key, value] of Object.entries(newer)) {
      result[key] = dictionary.has(key) && value && typeof value === "object" && result[key]
        ? { ...result[key], ...value } : value;
    }
    return result;
  };
  async function flush(leaving = false) {
    clearTimeout(timer);
    if (flight && leaving !== true) { const ok = await flight; return ok ? flush() : false; }
    // Unloading cannot wait for an older request. Its higher revision covers that request too, in case it dies.
    if (flight && leaving === true) pending = merge(sending, pending);
    if (!Object.keys(pending).length && !returns.size) return !lastError;
    const changes = pending;
    sending = changes;
    pending = {};
    const sent = ++seq;
    const request = (async () => {
      const abort = new AbortController();
      const timeout = setTimeout(() => abort.abort(), 15000);
      try {
        const receipts = returns.size ? Object.fromEntries(returns) : undefined;
        const body = JSON.stringify({ changes, client, seq: sent, returns: receipts });
        const response = await fetch("/api/workbench/state", { method: "POST",
          headers: { "Content-Type": "application/json", ...window.freehandAuthHeaders() }, body,
          signal: abort.signal,
          // keepalive has a shared byte quota, not a JavaScript character limit (notably for Chinese drafts).
          keepalive: leaving === true && new Blob([body]).size < 50000 });
        if (!response.ok) throw new Error((await response.json()).error || "Draft storage unavailable");
        for (const id of Object.keys(receipts || {})) {
          returns.delete(id);
          try { localStorage.removeItem(`draftReturn:${id}`); } catch { /* storage disabled */ }
        }
        await window.freehandDesktop?.ackUIState?.(changes);
        if (sent === seq) lastError = "";
      } catch (error) {
        // A pagehide save supersedes the older one; its late failure must not resurrect stale drafts or warnings.
        if (sent === seq) {
          pending = merge(changes, pending);
          const why = error.name === "AbortError" ? "the local service did not respond" : error.message;
          lastError = "Changes have not synced to the local service: " + why
            + ". Retrying automatically; keep this window open or export your draft.";
        }
      } finally { clearTimeout(timeout); }
      if (sent === seq) report();
      return !lastError;
    })();
    flight = request;
    await request;
    if (flight === request) { flight = null; sending = null; }
    return !lastError;
  }
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (known(key) && !(key in saved)) {
        imported.add(key);
        values[key] = nativeGet.call(localStorage, key);
        enqueue(key, values[key], null);
      }
    }
    for (const [key, value] of Object.entries(saved)) {
      try { nativeSet.call(localStorage, key, value); } catch { /* large attachments live on the server */ }
    }
  } catch { /* memory + the server also work when browser storage is disabled */ }
  Storage.prototype.getItem = function(key) {
    if (this === localStorage && known(String(key)) && key in values) return values[key];
    return nativeGet.call(this, key);
  };
  Storage.prototype.setItem = function(key, value) {
    key = String(key); value = String(value);
    if (this === localStorage && known(key)) {
      const old = values[key] ?? nativeGet.call(this, key);
      values[key] = value;
      enqueue(key, value, old);
      try { nativeSet.call(this, key, value); } catch { /* server remains the durable copy */ }
    } else nativeSet.call(this, key, value);
  };
  Storage.prototype.removeItem = function(key) {
    if (this === localStorage && known(key)) { enqueue(key, null, values[key]); delete values[key]; }
    nativeRemove.call(this, key);
  };
  addEventListener("storage", (event) => {
    if (known(event.key || "")) {
      imported.delete(event.key);
      if (dictionary.has(event.key)) received.add(event.key);
      if (event.newValue === null) delete values[event.key]; else values[event.key] = event.newValue;
    }
  });
  addEventListener("pagehide", () => { window.saveDrafts?.(); flush(true); });
  document.addEventListener("visibilitychange", () => { if (document.hidden) flush(); });
  addEventListener("online", () => flush());
  setInterval(() => { if (lastError) flush(); }, 5000);
  // On reload after a failed save, text and images can come from different stores. Only skip the parts
  // actually imported from this browser's copy. Equal text in an unrelated draft is not a receipt.
  function importedReturn(id, key, sid, current) {
    if (!id) return false;
    try {
      if (!JSON.parse(localStorage.getItem(`draftReturn:${id}`) || "[]").includes(key)) return false;
      if (imported.has(key)) return true;
      if (!sid || !received.has(key)) return false;
      const value = JSON.parse(values[key] || "{}")[sid];
      return value !== undefined && JSON.stringify(value) === JSON.stringify(current);
    } catch { return false; }
  }
  function ackReturns(sid, ids, draft) {
    // A storage event can make the restored draft look unchanged while the other tab's save is
    // still in flight. Persist our copy with the receipt even if the other tab never finishes.
    for (const [key, value] of Object.entries(draft)) {
      if (value.length && received.has(key) && !Object.hasOwn(pending[key] || {}, sid)) {
        enqueue(key, JSON.stringify({ [sid]: value }), null);
      }
    }
    for (const id of ids) returns.set(id, sid);
    try {
      const keys = ["freehand.drafts", "freehand.draftImages"].filter((key) =>
        values[key] && nativeGet.call(localStorage, key) === values[key]);
      for (const id of ids) localStorage.setItem(`draftReturn:${id}`, JSON.stringify(keys));
    } catch { /* The service still holds the return if browser storage is disabled. */ }
    void flush();
  }
  window.freehandStorage = { flush, ackReturns, importedReturn, get error() { return lastError; } };
})();
