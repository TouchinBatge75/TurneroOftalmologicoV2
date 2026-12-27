"use strict";
(() => {
  const key = "turnero-tema";
  let choice = null;
  try { choice = localStorage.getItem(key); } catch {}
  if (choice !== "light" && choice !== "dark")
    choice = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = choice;
  document.addEventListener("DOMContentLoaded", () => {
    const button = document.getElementById("tema");
    if (!button) return;
    const paint = () => {
      const dark = choice === "dark";
      button.textContent = dark ? "Tema claro" : "Tema oscuro";
      button.setAttribute("aria-pressed", String(dark));
    };
    paint();
    button.addEventListener("click", () => {
      choice = choice === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = choice;
      try { localStorage.setItem(key, choice); } catch {}
      paint();
    });
  });
})();
