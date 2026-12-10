const assert = require("node:assert/strict");
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch({ channel: "msedge", headless: false });
  try {
    const page = await browser.newPage({ baseURL: process.env.MIU_TEST_URL || "http://127.0.0.1:8092" });
    let live = { source: "live", enabled: false, online: false, status: "no-data", sample: null };
    await page.route("**/api/v1/telemetry/live/miu-body-01", route => route.fulfill({ json: live }));
    await page.goto("/");
    await page.getByLabel("Mật khẩu", {exact: true}).fill("test-miu-admin");
    await page.getByRole("button", {name: "Đăng nhập"}).click();
    await page.getByText("Thiết bị thật chưa được bật", { exact: true }).waitFor({ timeout: 10000 });
    live = {
      source: "live", enabled: true, online: true, status: "stale", age_ms: 40000,
      sample: { temperature_c: 25.0, humidity_pct: 55, quality: "valid" },
      current: {
        status: "fresh", sample: { temperature_c: 27.6, humidity_pct: 61, quality: "valid" },
      },
    };
    await page.reload();
    await page.getByText("Miu thật đang trực tuyến", { exact: true }).waitFor({ timeout: 10000 });
    assert.equal(await page.getByText("27.6 °C", { exact: true }).count(), 1);
    await page.getByText("Mẫu lịch sử gần nhất: 40 giây trước · lưu tối đa mỗi phút",
                         { exact: true }).waitFor({ timeout: 10000 });
    live = {...live, current: {status: "stale", sample: null}};
    await page.getByText("Mẫu từ ESP32 đã cũ", { exact: true }).waitFor({ timeout: 10000 });
    assert.equal(await page.locator("#live-temperature").textContent(), "—");
    console.log("PASS: live readings update independently of saved history and hide genuinely stale readings");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
