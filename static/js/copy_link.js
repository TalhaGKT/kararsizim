// Anket bağlantısını panoya kopyalar. Düğme yalnızca JavaScript çalışıyorsa görünür.
(() => {
  document.querySelectorAll(".copy-link").forEach((button) => {
    const status = button.parentElement.querySelector(".copy-status");
    const url = new URL(button.dataset.url, window.location.origin).href;
    button.hidden = false;
    button.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(url);
        status.textContent = "Kopyalandı ✓";
      } catch {
        status.textContent = url; // Pano kapalıysa elle kopyalanabilsin.
      }
    });
  });
})();
