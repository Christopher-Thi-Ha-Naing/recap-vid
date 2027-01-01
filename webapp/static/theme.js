"use strict";

// Light or dark. Loaded in the head, before the page is drawn, so it never flashes the wrong one.
// Follows the phone or PC until the button is used; then the choice is remembered.
const systemDark = matchMedia("(prefers-color-scheme: dark)");
let theme = null; // the person's own choice, if any
try {
  theme = localStorage.getItem("theme");
} catch { /* storage is blocked: the choice lasts until the page closes */ }

function applyTheme() {
  document.documentElement.dataset.theme = theme || (systemDark.matches ? "dark" : "light");
}

function switchTheme() {
  theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  try {
    localStorage.setItem("theme", theme);
  } catch { /* see above */ }
  applyTheme();
}

systemDark.addEventListener("change", applyTheme);
applyTheme();
