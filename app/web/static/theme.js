// Se carga en <head> para aplicar el tema guardado antes de pintar (evita el parpadeo).
try {
  var t = localStorage.getItem("linkhub-theme");
  if (t === "light" || t === "dark") document.documentElement.setAttribute("data-theme", t);
} catch (e) { /* sin storage */ }
