(() => {
  const html = document.documentElement;
  function applyTheme(mode) {
    html.dataset.theme = mode;
    const toggle = document.querySelector("[data-theme-toggle]");
    if (toggle) {
      toggle.setAttribute("aria-pressed", String(mode === "dark"));
      toggle.textContent = mode === "dark" ? "Tema: escuro" : "Tema: claro";
    }
  }
  let initial;
  try { initial = localStorage.getItem("helpdesk-theme"); } catch {}
  applyTheme(initial || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  document.addEventListener("DOMContentLoaded", () => {
    applyTheme(html.dataset.theme);
    document.querySelector("[data-theme-toggle]")?.addEventListener("click", () => {
      const mode = html.dataset.theme === "dark" ? "light" : "dark";
      try { localStorage.setItem("helpdesk-theme", mode); } catch {}
      applyTheme(mode);
    });

    const toastList = document.querySelector("[data-toasts]");
    function toast(text, error = false) {
      if (!toastList) return;
      const node = document.createElement("p");
      node.className = "toast" + (error ? " toast-error" : "");
      node.textContent = text;
      toastList.append(node);
      setTimeout(() => node.remove(), 5500);
    }
    toastList?.querySelectorAll(".toast").forEach((node) => setTimeout(() => node.remove(), 7000));

    const board = document.querySelector("[data-board]");
    if (board) {
      let dragged;
      let saving = false;
      async function move(card, target) {
        const form = card.querySelector("form");
        const select = form?.querySelector("select");
        if (!form || !target || saving || target.contains(card)) return;
        saving = true;
        const present = card.closest("[data-status]").dataset.status;
        const payload = new FormData(form);
        payload.set("status", target.dataset.status);
        try {
          const response = await fetch(form.action, {method:"POST", body:payload, headers:{Accept:"application/json"}});
          if (!response.ok || response.redirected) throw new Error();
          const data = await response.json();
          target.querySelector(".board-cards").prepend(card);
          select.value = target.dataset.status;
          const sla = card.querySelector("[data-sla]");
          sla.replaceChildren();
          if (data.sla_label) {
            const badge = document.createElement("span");
            badge.className = "badge " + (data.sla_state === "vencido" ? "down" : data.sla_state === "risco" ? "alta" : "");
            badge.textContent = data.sla_label;
            sla.append(badge);
          }
          board.querySelectorAll("[data-status]").forEach((column) => {
            column.querySelector("[data-count]").textContent = column.querySelectorAll("[data-ticket]").length;
          });
          toast("Status atualizado.");
        } catch {
          select.value = present;
          toast("Não foi possível atualizar o chamado.", true);
        } finally { saving = false; }
      }
      board.addEventListener("submit", (event) => {
        const card = event.target.closest("[data-ticket]");
        if (!card) return;
        event.preventDefault();
        const status = event.target.querySelector("select").value;
        move(card, Array.from(board.querySelectorAll("[data-status]")).find((col) => col.dataset.status === status));
      });
      board.addEventListener("dragstart", (event) => {
        const card = event.target.closest('[draggable="true"]');
        if (!card || event.target !== card || saving) return;
        dragged = card;
        event.dataTransfer.setData("text/plain", card.dataset.ticket);
        event.dataTransfer.effectAllowed = "move";
      });
      board.addEventListener("dragover", (event) => {
        if (dragged && event.target.closest("[data-status]")) event.preventDefault();
      });
      board.addEventListener("drop", (event) => {
        if (!dragged) return;
        event.preventDefault();
        move(dragged, event.target.closest("[data-status]"));
      });
      board.addEventListener("dragend", () => { dragged = null; });
    }

    const suggestions = document.getElementById("article-suggestions");
    const chooser = document.getElementById("id_category");
    if (suggestions && chooser) {
      const rows = JSON.parse(suggestions.textContent);
      const list = document.querySelector("[data-suggestions]");
      function update() {
        list.replaceChildren();
        for (const article of rows[chooser.value] || []) {
          const link = document.createElement("a");
          const item = document.createElement("li");
          link.href = article.url;
          link.textContent = article.title;
          item.append(link);
          list.append(item);
        }
        list.parentElement.hidden = !list.childElementCount;
      }
      chooser.addEventListener("change", update);
      update();
    }
  });
})();
