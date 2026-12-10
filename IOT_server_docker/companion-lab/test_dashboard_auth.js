const assert = require("node:assert/strict");
const {authHeaders} = require("./web/auth.js");
assert.deepEqual(authHeaders("GET", "secret"), {});
assert.deepEqual(authHeaders("POST", "secret"), {"X-CSRF-Token": "secret"});
assert.deepEqual(authHeaders("POST", ""), {});

const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(`${__dirname}/web/app.js`, "utf8");
const start = source.indexOf("async function request(");
const end = source.indexOf("async function sendCommand(", start);
const seen = [];
const context = {
  fetch: async (_, options) => {
    seen.push(options);
    return {ok: true, json: async () => ({ok: true})};
  },
  MiuAuth: {headers: () => ({"X-CSRF-Token": "safe"})},
};
vm.createContext(context);
vm.runInContext(source.slice(start, end), context);
context.request("/api/chat", {method: "POST", headers: {"Content-Type": "application/json"}})
  .then(() => assert.equal(seen[0].headers["X-CSRF-Token"], "safe"))
  .catch((error) => { console.error(error); process.exitCode = 1; });
