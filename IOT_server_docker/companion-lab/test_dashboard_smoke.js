const assert = require("node:assert/strict");
const path = require("node:path");
const os = require("node:os");
const {chromium} = require("playwright");

(async () => {
  const browser = await chromium.launch({channel: "msedge", headless: false});
  try {
    const page = await browser.newPage({baseURL: process.env.MIU_TEST_URL || "http://127.0.0.1:8092"});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto("/");
    await page.getByRole("heading", {name: "Chào bạn, Miu đang đợi."}).waitFor();
    await page.getByLabel("Mật khẩu", {exact: true}).fill("test-miu-admin");
    await page.getByRole("button", {name: "Đăng nhập"}).click();
    await page.getByRole("heading", {name: "Không khí quanh Miu"}).waitFor();
    await page.locator("#ai-mode").waitFor();
    assert.notEqual(await page.locator("#ai-mode").textContent(), "AI phản hồi mẫu",
                    "live dashboard must not promise synthetic AI responses");
    await page.getByText("Bé đang offline", {exact: true}).waitFor();
    assert.equal(await page.getByText("26.6", {exact: true}).count(), 0,
                 "simulation must not be presented as a live sensor reading");
    await page.getByRole("button", {name: "30 ngày"}).click();
    await page.getByRole("button", {name: "Cài đặt & dữ liệu"}).click();
    await page.getByRole("heading", {name: "Dữ liệu đã lưu"}).waitFor();
    assert.equal(await page.getByRole("heading", {name: "Không khí quanh Miu"}).isVisible(), false,
                 "switching tabs must hide overview content");
    await page.locator("#key-settings").evaluate(element => element.open = true);
    await page.locator("#groq-key").fill("gsk_test_local_only_123456789");
    await page.locator("#save-key").click();
    await page.getByText(/Key đã mã hóa.*khởi động lại/).waitFor();
    assert.equal(await page.getByText("sẽ mất khi server khởi động lại").count(), 0,
                 "key status must not claim loss on restart");
    await page.getByRole("button", {name: "Tổng quan"}).click();
    for (const viewport of [{name: "desktop", width: 1360, height: 900},
                            {name: "mobile", width: 390, height: 844}]) {
      await page.setViewportSize(viewport);
      await page.screenshot({path: path.join(os.tmpdir(), `miu-${viewport.name}.png`), fullPage: true});
      const overflow = await page.evaluate(() =>
        document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert(overflow <= 1, `${viewport.name} horizontal overflow ${overflow}px`);
    }
    assert.deepEqual(errors, []);
    await page.getByRole("button", {name: "Đăng xuất"}).click();
    await page.getByRole("heading", {name: "Chào bạn, Miu đang đợi."}).waitFor();
    console.log("PASS: authenticated tabs, logout, desktop/mobile overflow; screenshots in temp directory");
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
