"use strict";
document.getElementById("salir-pantallas").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.currentTarget;
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    const r = await fetch(form.action, {method:"POST", credentials:"same-origin",
      headers:{"X-CSRFToken":form.elements.csrf_token.value}});
    if (!r.ok) throw new Error();
    window.location.assign("/login");
  } catch (_) {
    button.disabled = false;
    window.alert("No se pudo cerrar sesión. Inténtalo de nuevo.");
  }
});
