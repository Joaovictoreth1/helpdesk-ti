(() => {
  const data = JSON.parse(document.getElementById("chart-data").textContent);
  const trendCanvas = document.getElementById("trend-chart");
  const statusCanvas = document.getElementById("status-chart");
  if (window.Chart) {
    const blue = "#2864eb";
    const fill = trendCanvas.getContext("2d").createLinearGradient(0, 0, 0, 200);
    fill.addColorStop(0, "rgba(40,100,235,.21)");
    fill.addColorStop(1, "rgba(40,100,235,.015)");
    const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const shared = { responsive: true, maintainAspectRatio: false, animation: !reducedMotion, locale: "pt-BR", plugins: { legend: { display: false } } };
    new Chart(trendCanvas, {
      type: "line",
      data: { labels: data.days, datasets: [{ label: "Novos chamados", data: data.trend, borderColor: blue, backgroundColor: fill, fill: true, tension: 0.34, borderWidth: 2.5, pointRadius: 3, pointHoverRadius: 5, pointBackgroundColor: "#fff", pointBorderWidth: 2 }] },
      options: { ...shared, interaction: { intersect: false, mode: "index" }, scales: {
        x: { grid: { display: false }, border: { display: false }, ticks: { color: "#8293ad", maxTicksLimit: 10 } },
        y: { beginAtZero: true, suggestedMax: 4, grid: { color: "#8193ae45" }, border: { display: false }, ticks: { precision: 0, color: "#8293ad", padding: 8 } },
      } },
    });
    const hasTickets = data.status.some(Boolean);
    new Chart(statusCanvas, {
      type: "doughnut",
      data: { labels: hasTickets ? data.statusLabels : ["Sem chamados"], datasets: [{
        data: hasTickets ? data.status : [1],
        backgroundColor: hasTickets ? ["#2864eb", "#8b5bea", "#f59b26", "#18a87d", "#a5b1c3"] : ["#e8edf5"],
        borderWidth: hasTickets ? 3 : 0,
      }] },
      options: { ...shared, cutout: "76%", plugins: { ...shared.plugins, tooltip: { enabled: hasTickets } } },
    });
  } else {
    trendCanvas.hidden = true;
    const fallback = document.getElementById("trend-fallback");
    fallback.textContent = data.days.map((day, index) => day + ": " + data.trend[index]).join(" · ");
    fallback.hidden = false;
  }

  const panel = document.getElementById("infraestrutura");
  const grid = document.getElementById("device-grid");
  const refresh = document.getElementById("infra-refresh");
  const formatter = new Intl.DateTimeFormat("pt-BR", {
    timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
  });
  const number = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });
  const icons = {
    servidor: "M3 5h18v6H3zm0 8h18v6H3zM7 8h.01M7 16h.01M11 8h6m-6 8h6",
    switch: "M3 7h18v10H3zm4 4h2m2 0h2m2 0h2M7 14h2m2 0h2m2 0h2",
    banco: "M4 5c0-4 16-4 16 0s-16 4-16 0zm0 0v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0",
  };

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function deviceIcon(type) {
    const namespace = "http://www.w3.org/2000/svg";
    const box = element("span", "icon-box");
    const icon = document.createElementNS(namespace, "svg");
    const path = document.createElementNS(namespace, "path");
    icon.setAttribute("viewBox", "0 0 24 24");
    icon.setAttribute("aria-hidden", "true");
    icon.setAttribute("fill", "none");
    icon.setAttribute("stroke", "currentColor");
    icon.setAttribute("stroke-width", "1.7");
    icon.setAttribute("stroke-linecap", "round");
    icon.setAttribute("stroke-linejoin", "round");
    path.setAttribute("d", icons[type] || icons.servidor);
    icon.append(path);
    box.append(icon);
    return box;
  }

  function deviceCard(device) {
    const card = element("article", "device");
    const top = element("div", "device-top");
    top.append(deviceIcon(device.type), element("span", "badge " + device.status, device.status_label));
    card.append(top, element("h3", "", device.name), element("p", "", device.type_label));
    const details = device.details || {};
    const rows = [];
    if (device.latency_ms !== null) rows.push([details.protocol || "Latência", number.format(device.latency_ms) + " ms"]);
    if (details.interfaces) {
      rows.push([details.interfaces_partial ? "Amostra de portas" : "Portas", details.interfaces.up + " ativas / " + details.interfaces.down + " inativas"]);
    }
    if (details.uptime_seconds !== undefined) {
      const uptime = details.uptime_seconds;
      rows.push(["Tempo ativo", Math.floor(uptime / 86400) + " d " + Math.floor(uptime % 86400 / 3600) + " h"]);
    }
    if (details.system_name) rows.push(["Nome SNMP", details.system_name]);
    if (details.active_connections !== undefined) rows.push(["Conexões ativas", String(details.active_connections)]);
    if (details.version) rows.push(["Versão", details.version]);
    const metrics = element("dl", "device-metrics");
    for (const [label, value] of rows) {
      const row = element("div");
      row.append(element("dt", "", label), element("dd", "", value));
      metrics.append(row);
    }
    if (rows.length) card.append(metrics);
    if (details.error) card.append(element("p", "device-error", details.error));
    const checked = device.checked_at ? formatter.format(new Date(device.checked_at)) : "Aguardando primeira leitura";
    card.append(element("p", "device-time", device.checked_at ? "Verificado em " + checked : checked));
    return card;
  }

  function render(devices) {
    if (devices.length) grid.replaceChildren(...devices.map(deviceCard));
    else grid.replaceChildren(element("p", "empty", "Nenhum dispositivo habilitado. Cadastre os equipamentos no painel administrativo."));
  }

  async function poll() {
    try {
      const response = await fetch(panel.dataset.statusUrl, { cache: "no-store", headers: { Accept: "application/json" } });
      if (!response.ok || response.redirected) throw new Error("Status indisponível");
      const payload = await response.json();
      render(payload.devices);
      refresh.textContent = "Atualiza a cada 30 s";
    } catch {
      refresh.textContent = "Falha ao atualizar · mantendo última leitura";
    } finally {
      setTimeout(poll, 30000);
    }
  }

  render(JSON.parse(document.getElementById("initial-devices").textContent));
  setTimeout(poll, 30000);
})();
