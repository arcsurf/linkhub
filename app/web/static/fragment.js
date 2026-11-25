// Flujo de Trello: el token llega en el fragmento (#token=…), que el navegador no envía al servidor.
// Se lee acá y se manda por POST (con CSRF) a LinkHub; después se borra de la barra de direcciones.
(function () {
  "use strict";
  var form = document.getElementById("fragment-form");
  if (!form) return;
  var params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  var token = params.get("token") || "";
  history.replaceState(null, "", window.location.pathname + window.location.search);
  form.querySelector("[name=token]").value = token;
  if (!token) form.querySelector("[name=error]").value = params.get("error") || "sin_token";
  form.submit();
})();
