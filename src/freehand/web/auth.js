// The one-time address token, kept for this origin only. Cookies are host-scoped, not port-scoped, so another
// service on this machine would receive one; the token must never become ambient. The page strips it from the
// address and sends it in an Authorization header. URLs a browser loads itself (images, PDFs, EventSource, the UI
// bootstrap) get a short-lived path-scoped ticket, never the session token.
(() => {
  "use strict";
  const KEY = "freehandAuthToken";
  const params = new URLSearchParams(location.search);
  const given = params.get("token");
  const stored = () => {
    try { return localStorage.getItem(KEY) || sessionStorage.getItem(KEY) || ""; } catch { return ""; }
  };
  if (given) {
    try { localStorage.setItem(KEY, given); } catch { /* storage refused: keep it in memory */ }
    try { sessionStorage.setItem(KEY, given); } catch { /* storage refused: keep it in memory */ }
    params.delete("token");
    const query = params.toString();
    history.replaceState(null, "", location.pathname + (query ? `?${query}` : "") + location.hash);
  }
  const token = given || stored();
  window.freehandAuthHeaders = () => ({ Authorization: `Bearer ${token}` });
  // state.js needs the saved UI state before app.js reads it. One blocking local ticket request keeps that order
  // and avoids putting the session token in the script URL.
  if (token) {
    try {
      const request = new XMLHttpRequest();
      request.open("GET", "/api/ticket?scope=" + encodeURIComponent("/api/workbench/bootstrap.js"), false);
      request.setRequestHeader("Authorization", `Bearer ${token}`);
      request.send();
      const ticket = request.status === 200 ? (JSON.parse(request.responseText || "{}").ticket || "") : "";
      if (ticket) {
        document.write(`<script src="/api/workbench/bootstrap.js?ticket=${encodeURIComponent(ticket)}"><\/script>`);
      }
    } catch { /* the page still works without recovered UI state */ }
  }
})();
