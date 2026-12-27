// Anket formunda seçenek alanı ekler ve siler. Asıl kontrol sunucudadır.
(() => {
  const form = document.getElementById("poll-form");
  const list = document.getElementById("option-list");
  const addButton = document.getElementById("add-option");
  const min = Number(form.dataset.minOptions);
  const max = Number(form.dataset.maxOptions);

  function refresh() {
    const rows = [...list.children];
    rows.forEach((row, index) => {
      const input = row.querySelector("input");
      const removeButton = row.querySelector("button");
      input.placeholder = `${index + 1}. seçenek`;
      input.setAttribute("aria-label", `${index + 1}. seçenek`);
      removeButton.setAttribute("aria-label", `${index + 1}. seçeneği sil`);
      removeButton.hidden = rows.length <= min;
    });
    addButton.disabled = rows.length >= max;
  }

  addButton.addEventListener("click", () => {
    if (list.children.length >= max) return;
    const row = list.lastElementChild.cloneNode(true);
    const input = row.querySelector("input");
    input.value = "";
    list.append(row);
    refresh();
    input.focus();
  });

  list.addEventListener("click", (event) => {
    const removeButton = event.target.closest(".option-remove");
    if (!removeButton || list.children.length <= min) return;
    const row = removeButton.closest(".option-field");
    const neighbor = row.nextElementSibling || row.previousElementSibling;
    row.remove();
    refresh();
    neighbor.querySelector("input").focus();
  });

  addButton.hidden = false;
  refresh();
})();
