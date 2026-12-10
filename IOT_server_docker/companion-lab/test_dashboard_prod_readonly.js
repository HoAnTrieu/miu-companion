const assert = require("node:assert/strict");
const {chromium} = require("playwright");

(async () => {
  const browser = await chromium.launch({channel: "msedge", headless: false});
  try {
    const page = await browser.newPage({baseURL: process.env.MIU_TEST_URL || "http://127.0.0.1:8091"});
    await page.goto("/");
    await page.getByLabel("Mật khẩu", {exact: true}).fill("test-miu-admin");
    await page.getByRole("button", {name: "Đăng nhập"}).click();
    await page.getByRole("heading", {name: "Không khí quanh Miu"}).waitFor();
    const result = await page.evaluate(async () =>
      (await fetch("/api/v1/telemetry/live/miu-body-01")).json());
    assert.equal(result.source, "live");
    const settings = await page.evaluate(async () =>
      (await fetch("/api/v1/settings/groq")).json());
    const audio = await page.evaluate(async () =>
      (await fetch("/api/v1/audio/live/miu-body-01")).json());
    console.log(`web live: enabled=${result.enabled} online=${result.online} status=${result.status} groq_configured=${settings.configured}`);
    console.log(`latest device turn: status=${audio.status} speech_status=${audio.speech_status || "none"} reply_chars=${audio.reply?.length || 0}`);
    if (audio.status === "error") console.log(`latest device error: ${audio.error || "unspecified"}`);
    if (audio.speech_status === "ready" && audio.id) {
      const reply = await page.evaluate(async (id) => {
        const response = await fetch(`/api/v1/audio/live/miu-body-01/device/reply/${id}`);
        return {status: response.status, length: response.headers.get("content-length"),
                type: response.headers.get("content-type")};
      }, audio.id);
      console.log(`browser-only speaker HTTP probe (not ESP32 playback): status=${reply.status} length=${reply.length} type=${reply.type}`);
    }
    await page.getByRole("button", {name: "Đăng xuất"}).click();
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
