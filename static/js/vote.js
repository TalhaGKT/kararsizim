// Sayfa yenilenmeden oy verir ve sonuçları gösterir. Asıl kontrol sunucudadır.
(() => {
  function showResults(form, data) {
    data.options.forEach(({ id, votes, percent }) => {
      const row = form.querySelector(`[data-option-id="${id}"]`);
      if (!row) return;
      row.querySelector("input")?.remove();
      row.querySelector(".option-mark").hidden = id !== data.voted_option_id;
      row.querySelector(".option-result").textContent = `%${percent} · ${votes} oy`;
      row.querySelector(".option-bar").style.width = `${percent}%`;
    });
    form.querySelector(".poll-total").textContent = `Toplam ${data.total_votes} oy`;
    form.querySelector("button")?.remove();
  }

  function showStatus(form, message, isError) {
    const status = form.querySelector(".vote-status");
    status.textContent = message;
    status.classList.toggle("is-error", isError);
    return status;
  }

  async function vote(form, button, optionId) {
    button.disabled = true;
    showStatus(form, "", false);
    try {
      const response = await fetch(form.action, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": form.elements.csrfmiddlewaretoken.value,
        },
        body: JSON.stringify({ option_id: optionId }),
      });
      if (response.status === 403) {
        showStatus(form, "Oturumun değişmiş. Sayfayı yenileyip tekrar dene.", true);
        return;
      }
      const data = await response.json();
      if (response.ok || response.status === 409) {
        showResults(form, data);
        showStatus(form, data.error || "Oyun kaydedildi!", !response.ok).focus();
        return;
      }
      showStatus(form, data.error, true);
    } catch {
      showStatus(form, "Oy gönderilemedi. Bağlantını kontrol edip tekrar dene.", true);
    }
    button.disabled = false;
  }

  document.querySelectorAll(".vote-form").forEach((form) => {
    const button = form.querySelector("button");
    if (!button) return;
    form.addEventListener("change", () => {
      button.disabled = false;
    });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const selected = form.querySelector("input[name=option]:checked");
      if (selected && !button.disabled) vote(form, button, Number(selected.value));
    });
  });
})();
