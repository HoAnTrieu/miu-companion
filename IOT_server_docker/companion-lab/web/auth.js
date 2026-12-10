"use strict";

function authHeaders(method, csrf) {
  return method !== "GET" && csrf ? {"X-CSRF-Token": csrf} : {};
}

if (typeof module !== "undefined") module.exports = {authHeaders};

if (typeof window !== "undefined") {
  let csrf = "";
  const gate = document.getElementById("login-gate");
  const status = document.getElementById("login-status");
  const page = document.getElementById("page");
  function setSession(value) {
    csrf = value || "";
    gate.hidden = Boolean(csrf);
    page.hidden = !csrf;
    if (csrf) document.dispatchEvent(new Event("miu:authenticated"));
  }
  window.MiuAuth = {
    get ready() { return Boolean(csrf); },
    headers(method) { return authHeaders(method, csrf); },
    async logout() {
      await fetch("/api/v1/auth/logout", {method: "POST",
        headers: {"Content-Type": "application/json", ...authHeaders("POST", csrf)},
        body: "{}"});
      setSession("");
    },
  };

  document.getElementById("login-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      const response = await fetch("/api/v1/auth/login", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({username: form.elements.username.value,
                              password: form.elements.password.value}),
      });
      const result = await response.json();
      if (!response.ok) throw Error(result.error || "Đăng nhập không thành công.");
      form.reset();
      status.textContent = "";
      setSession(result.csrf);
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  document.getElementById("logout").addEventListener("click", () => window.MiuAuth.logout());
  document.getElementById("password-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const note = document.getElementById("password-status");
    try {
      const response = await fetch("/api/v1/auth/password", {
        method: "POST",
        headers: {"Content-Type": "application/json", ...authHeaders("POST", csrf)},
        body: JSON.stringify({current: form.elements.current.value,
                              new: form.elements.newPassword.value}),
      });
      const result = await response.json();
      if (!response.ok) throw Error(result.error || "Chưa đổi được mật khẩu.");
      form.reset();
      note.textContent = "Đã đổi mật khẩu. Đăng nhập lại để tiếp tục.";
      setSession("");
    } catch (error) {
      note.textContent = error.message;
    }
  });
  fetch("/api/v1/auth/session").then((response) => response.json())
    .then((result) => setSession(result.authenticated ? result.csrf : ""))
    .catch(() => { status.textContent = "Không kết nối được server. Kiểm tra mạng LAN."; });
}
