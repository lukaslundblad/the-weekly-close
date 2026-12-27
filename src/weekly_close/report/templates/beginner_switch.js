// Remembers the beginner mode button in this browser, so the choice holds from
// week to week. Runs right after the button, before the notes are drawn.
(() => {
  const KEY = "weekly-close-beginner-mode";
  const box = document.getElementById("beginner-mode");
  const restore = () => {
    try {
      const saved = localStorage.getItem(KEY);
      if (saved !== null) box.checked = saved === "on";
    } catch { /* storage is blocked: the button still works on this page */ }
  };
  restore();
  // Going back in the browser can show a page as it was before a later click.
  addEventListener("pageshow", restore);
  box.addEventListener("change", () => {
    try {
      localStorage.setItem(KEY, box.checked ? "on" : "off");
    } catch { /* as above */ }
  });
})();
