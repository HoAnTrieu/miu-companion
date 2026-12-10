"use strict";

function chartPoints(rows, width, height, field) {
  if (!rows.length) return [];
  const times = rows.map((row) => row.sampled_ms);
  const values = rows.map((row) => row[field]);
  const low = Math.min(...values) - 1;
  const high = Math.max(...values) + 1;
  const first = Math.min(...times);
  const span = Math.max(1, Math.max(...times) - first);
  return rows.map((row) => ({
    x: (row.sampled_ms - first) / span * width,
    y: height - (row[field] - low) / (high - low) * height,
    time: row.sampled_ms,
    value: row[field],
  }));
}

function formatSeriesTick(stamp, period) {
  return new Intl.DateTimeFormat("vi-VN", {
    ...(period === "month" ? {day: "2-digit", month: "2-digit"} :
        {hour: "2-digit", minute: "2-digit"}),
  }).format(new Date(stamp));
}

function lineSegments(rows, width, height, field, bucketMs) {
  const coords = chartPoints(rows, width, height, field);
  const segments = [];
  for (const point of coords) {
    const previous = segments.at(-1)?.at(-1);
    if (!previous || point.time - previous.time > bucketMs * 2) segments.push([]);
    segments.at(-1).push(point);
  }
  return segments;
}

if (typeof module !== "undefined") module.exports = {chartPoints, formatSeriesTick, lineSegments};
if (typeof window !== "undefined") {
  window.MiuChart = {chartPoints, formatSeriesTick, lineSegments};
  const chart = document.getElementById("history-chart");
  if (chart) {
    let period = "day";
    const periods = {hour: 60000, day: 3600000, month: 86400000};
    const empty = document.getElementById("history-empty");
    const status = document.getElementById("history-freshness");
    const fill = (id, rows, field) => {
      const segments = lineSegments(rows, 600, 180, field, periods[period]);
      document.getElementById(id).setAttribute("d", segments.map((segment) =>
        segment.map((point, index) =>
          `${index ? "L" : "M"}${point.x.toFixed(1)} ${point.y.toFixed(1)}`).join(" ")).join(" "));
    };
    async function refreshHistory() {
      if (!window.MiuAuth?.ready) return;
      try {
        const [series, live] = await Promise.all([
          fetch(`/api/v1/telemetry/live/miu-body-01/series?period=${period}`).then((r) => r.json()),
          fetch("/api/v1/telemetry/live/miu-body-01").then((r) => r.json()),
        ]);
        const rows = series.points || [];
        fill("temperature-line", rows, "temperature_c");
        fill("humidity-line", rows, "humidity_pct");
        empty.hidden = rows.length > 0;
        if (!rows.length) empty.textContent = "Chưa có mẫu DHT11 thật trong khoảng này.";
        document.getElementById("history-range").textContent = rows.length ?
          `${formatSeriesTick(rows[0].sampled_ms, period)} – ${formatSeriesTick(rows.at(-1).sampled_ms, period)} · ${rows.length} mốc dữ liệu` : "";
        const sample = live.sample;
        document.getElementById("history-temperature").textContent = sample?.temperature_c?.toFixed(1) ?? "—";
        document.getElementById("history-humidity").textContent =
          `${sample?.humidity_pct ?? "—"} %RH`;
        status.textContent = sample ? (live.online ? "Mẫu lưu theo phút · ESP32 trực tuyến" :
          "Mẫu lưu gần nhất · ESP32 ngoại tuyến") : "Chưa có mẫu thật";
      } catch {
        empty.hidden = false;
        empty.textContent = "Chưa đọc được lịch sử. Kiểm tra kết nối tới server.";
      }
    }
    document.querySelectorAll("[data-period]").forEach((button) => {
      button.addEventListener("click", () => {
        period = button.dataset.period;
        document.querySelectorAll("[data-period]").forEach((item) =>
          item.setAttribute("aria-pressed", String(item === button)));
        refreshHistory();
      });
    });
    document.querySelectorAll("[data-tab-target]").forEach((button) => {
      button.addEventListener("click", () => {
        for (const tab of document.querySelectorAll("[data-tab-target]")) {
          const active = tab === button;
          document.getElementById(tab.dataset.tabTarget).hidden = !active;
          tab.classList.toggle("tab-active", active);
          if (active) tab.setAttribute("aria-current", "page");
          else tab.removeAttribute("aria-current");
        }
      });
    });
    document.getElementById("download-history").addEventListener("click", async () => {
      const output = document.getElementById("export-status");
      const from = document.getElementById("history-from").value;
      const to = document.getElementById("history-to").value;
      if (!from || !to) {
        output.textContent = "Chọn ngày bắt đầu và kết thúc (tối đa 31 ngày).";
        return;
      }
      const start = new Date(`${from}T00:00:00`).getTime();
      const end = new Date(`${to}T23:59:59.999`).getTime();
      if (end < start || end - start > 31 * 86400000) {
        output.textContent = "Chọn khoảng thời gian tối đa 31 ngày.";
        return;
      }
      try {
        const response = await fetch(`/api/v1/telemetry/live/miu-body-01/export.csv?from_ms=${start}&to_ms=${end}`);
        if (!response.ok) throw Error("Server không xuất được dữ liệu.");
        const url = URL.createObjectURL(await response.blob());
        const link = document.createElement("a");
        link.href = url;
        link.download = `miu-dht11-${from}-${to}.csv`;
        link.click();
        URL.revokeObjectURL(url);
        output.textContent = "Đã tải tệp CSV.";
      } catch (error) {
        output.textContent = error.message;
      }
    });
    document.addEventListener("miu:authenticated", refreshHistory);
    setInterval(refreshHistory, 60000);
  }
}
