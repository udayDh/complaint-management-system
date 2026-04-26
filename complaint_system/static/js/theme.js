(function () {
  const KEY = "ocms_theme"; // "light" or "dark"

  function apply(theme) {
    document.body.classList.toggle("theme-dark", theme === "dark");
    document.body.classList.toggle("theme-light", theme !== "dark");

    const btn = document.getElementById("themeToggleBtn");
    if (btn) {
      btn.innerHTML = theme === "dark"
        ? '<i class="bi bi-sun-fill"></i>'
        : '<i class="bi bi-moon-fill"></i>';
      btn.setAttribute("aria-label", theme === "dark" ? "Switch to light mode" : "Switch to dark mode");
    }
  }

  // expose for button onclick
  window.toggleTheme = function () {
    const current = localStorage.getItem(KEY) || "light";
    const next = current === "dark" ? "light" : "dark";
    localStorage.setItem(KEY, next);
    apply(next);
  };

  // init on load
  document.addEventListener("DOMContentLoaded", () => {
    const saved = localStorage.getItem(KEY) || "light";
    apply(saved);
  });
})();

