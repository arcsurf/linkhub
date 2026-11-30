// LinkHub panel: tema, buscador, copiar al portapapeles y confirmaciones. Sin dependencias.
(function () {
  "use strict";

  // ---- tema (claro / oscuro / sistema)
  function storedTheme() {
    try { return localStorage.getItem("linkhub-theme"); } catch (e) { return null; }
  }
  function applyTheme(t) {
    if (t === "light" || t === "dark") document.documentElement.setAttribute("data-theme", t);
    else document.documentElement.removeAttribute("data-theme");
  }
  applyTheme(storedTheme());
  document.addEventListener("click", function (ev) {
    var btn = ev.target.closest("[data-theme-toggle]");
    if (!btn) return;
    var dark = document.documentElement.getAttribute("data-theme") === "dark" ||
      (!document.documentElement.getAttribute("data-theme") && matchMedia("(prefers-color-scheme: dark)").matches);
    var next = dark ? "light" : "dark";
    applyTheme(next);
    try { localStorage.setItem("linkhub-theme", next); } catch (e) { /* sin storage */ }
  });

  // ---- selector de idioma: cambia al elegir
  document.addEventListener("change", function (ev) {
    var form = ev.target.closest("[data-lang-picker]");
    if (form) form.submit();
  });

  // ---- confirmaciones en formularios destructivos
  document.addEventListener("submit", function (ev) {
    var msg = ev.target.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) ev.preventDefault();
  });

  // ---- copiar
  document.addEventListener("click", function (ev) {
    var btn = ev.target.closest("[data-copy]");
    if (!btn) return;
    var src = document.getElementById(btn.getAttribute("data-copy"));
    if (!src) return;
    var text = src.innerText.trim();
    var done = function () {
      var old = btn.textContent;
      btn.textContent = document.body.getAttribute("data-copied") || "Copied";
      setTimeout(function () { btn.textContent = old; }, 1400);
    };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done);
    else {
      var ta = document.createElement("textarea");
      ta.value = text; document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); done(); } finally { document.body.removeChild(ta); }
    }
  });

  // ---- filas clicables (registros)
  document.addEventListener("click", function (ev) {
    var row = ev.target.closest("tr[data-href]");
    if (row && !ev.target.closest("a,button,form")) window.location = row.getAttribute("data-href");
  });

  // ---- Instalar: filtro de clientes MCP por texto y por tipo
  (function () {
    var box = document.getElementById("clients");
    if (!box) return;
    var search = document.getElementById("client-search");
    var items = Array.prototype.slice.call(box.querySelectorAll("details.client"));
    var kind = "";
    function apply() {
      var q = (search && search.value || "").trim().toLowerCase();
      items.forEach(function (el) {
        var ok = (!kind || el.getAttribute("data-kind") === kind) &&
          (!q || el.getAttribute("data-name").indexOf(q) !== -1);
        el.hidden = !ok;
        if (q && ok) el.open = true;
      });
    }
    if (search) search.addEventListener("input", apply);
    document.addEventListener("click", function (ev) {
      var b = ev.target.closest("[data-kind]");
      if (!b || b.tagName !== "BUTTON") return;
      kind = b.getAttribute("data-kind");
      document.querySelectorAll(".client-filter [data-kind]").forEach(function (x) {
        x.classList.toggle("active", x === b);
      });
      apply();
    });
    if (location.hash.indexOf("#client-") === 0) {
      var t = document.getElementById(location.hash.slice(1));
      if (t) t.open = true;
    }
  })();

  // ---- buscador de conexiones (Ctrl/Cmd + K)
  var input = document.getElementById("app-search");
  if (!input) return;
  var cards = Array.prototype.slice.call(document.querySelectorAll("[data-search]"));
  var sections = Array.prototype.slice.call(document.querySelectorAll("[data-section]"));
  var empty = document.getElementById("search-empty");
  function norm(s) { return s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); }
  function filter() {
    var q = norm(input.value.trim());
    var shown = 0;
    cards.forEach(function (c) {
      var ok = !q || norm(c.getAttribute("data-search")).indexOf(q) !== -1;
      c.classList.toggle("hidden", !ok);
      if (ok) shown++;
    });
    sections.forEach(function (s) {
      s.classList.toggle("hidden", !s.querySelector("[data-search]:not(.hidden)"));
    });
    if (empty) empty.classList.toggle("hidden", shown !== 0);
  }
  input.addEventListener("input", filter);
  document.addEventListener("keydown", function (ev) {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") { ev.preventDefault(); input.focus(); input.select(); }
    if (ev.key === "Escape" && document.activeElement === input) { input.value = ""; filter(); input.blur(); }
  });
})();
