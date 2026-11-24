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
      btn.textContent = "Copiado";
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
