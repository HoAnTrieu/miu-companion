const assert = require("node:assert/strict");
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch({ channel: "msedge", headless: false });
  try {
    const page = await browser.newPage({ baseURL: process.env.MIU_TEST_URL || "http://127.0.0.1:8092" });
    await page.route("**/api/v1/telemetry/live/miu-body-01", route =>
      route.fulfill({ json: {
        source: "live", enabled: true, online: false, status: "stale", age_ms: 90000,
        sample: { temperature_c: 28.4, humidity_pct: 64, sampled_ms: 1733700000000 },
        current: {status: "no-data", sample: null},
      }}));
    await page.goto("/");
    await page.getByLabel("Mật khẩu", {exact: true}).fill("test-miu-admin");
    await page.getByRole("button", {name: "Đăng nhập"}).click();
    await page.getByText("Mẫu lịch sử gần nhất: 90 giây trước · lưu tối đa mỗi phút",
                         { exact: true }).waitFor({ timeout: 10000 });
    await page.getByText("Miu thật chưa kết nối", { exact: true }).waitFor({ timeout: 10000 });
    assert.equal(await page.locator("#live-temperature").textContent(), "—");
    console.log("PASS: dashboard labels persisted stale sensor data without claiming it is live");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
