const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

async function main() {
  const source = fs.readFileSync(`${__dirname}/web/app.js`, "utf8");
  const snippet = source.slice(source.indexOf('let liveAudioStatus = "waiting";'),
                               source.indexOf('byId("key-form").addEventListener'));
  const events = [];
  let response = {status: "processed", id: "old", transcript: "cũ", reply: "cũ"};
  const context = {
    request: async () => response,
    micStatus: {textContent: ""},
    input: {value: ""},
    setPhase: (phase) => events.push(phase),
    addMessage: (_, text) => events.push(text),
    miuFace: {react: () => {}},
    speak: (text) => events.push(`speak:${text}`),
  };
  vm.createContext(context);
  vm.runInContext(snippet, context);
  await context.pollLiveAudio();
  assert.deepEqual(events, [], "do not replay old voice on dashboard load");
  response = {status: "processed", id: "new", transcript: "mới", reply: "xin chào"};
  await context.pollLiveAudio();
  assert(events.includes("xin chào"), "device reply text must be shown");
  assert(!events.includes("speak:xin chào"), "browser TTS must not compete with ESP32 TTS");
  response = {...response, speech_status: "ready"};
  await context.pollLiveAudio();
  assert(context.micStatus.textContent.includes("sẵn sàng"),
         "successful device TTS must not leave processing text forever");
  response = {...response, speech_status: "error"};
  await context.pollLiveAudio();
  assert(context.micStatus.textContent.includes("loa ESP32"),
         "TTS failure must be visible after a transcript succeeds");
  response = {status: "error", id: "failed-1", error: "Không nghe rõ."};
  await context.pollLiveAudio();
  assert(events.includes("Không nghe rõ."));
  response = {status: "error", id: "failed-2", error: "Lần sau lỗi khác."};
  await context.pollLiveAudio();
  assert(events.includes("Lần sau lỗi khác."), "new error must not be hidden by old error");
  const fastEvents = [];
  let fastResponse = {status: "waiting"};
  const fastContext = {
    ...context,
    request: async () => fastResponse,
    setPhase: () => {},
    addMessage: () => {},
    speak: (text) => fastEvents.push(text),
  };
  vm.createContext(fastContext);
  vm.runInContext(snippet, fastContext);
  await fastContext.pollLiveAudio();
  fastResponse = {status: "processed", id: "first-new", reply: "nghe rõ"};
  await fastContext.pollLiveAudio();
  assert.deepEqual(fastEvents, [], "device speech is played by ESP32, not the browser");

  const recording = {type: "audio/webm"};
  let timeoutCallback;
  let networkSignal;
  let hang = true;
  const browser = {
    AbortController,
    recording,
    micStatus: {},
    transcribe: {},
    microphone: {},
    input: {focus() {}},
    interaction: "idle",
    setPhase(phase) { browser.interaction = phase; },
    setTimeout(callback, delay) {
      assert(delay > 0 && delay <= 35000, "the user must not wait indefinitely");
      timeoutCallback = callback;
      return 1;
    },
    clearTimeout() { timeoutCallback = undefined; },
    fetch(path, options) {
      assert.equal(path, "/api/transcribe");
      assert.equal(options.body, recording, "the same recording remains available to retry");
      networkSignal = options.signal;
      if (!hang) return {ok: true, json: async () => ({text: "xin chào"})};
      return new Promise((_, reject) => networkSignal?.addEventListener(
        "abort", () => reject(networkSignal.reason), {once: true},
      ));
    },
  };
  vm.createContext(browser);
  const requestStart = source.indexOf("async function request(");
  const transcribeStart = source.indexOf("async function transcribeRecording(");
  vm.runInContext(source.slice(requestStart, source.indexOf("function showResult(", requestStart)) +
    source.slice(transcribeStart, source.indexOf('transcribe.addEventListener("click"', transcribeStart)), browser);
  const stalled = browser.transcribeRecording(false);
  assert.equal(browser.microphone.disabled, true);
  assert.equal(typeof timeoutCallback, "function", "a stalled transcription must have a deadline");
  timeoutCallback();
  await stalled;
  assert.equal(networkSignal.aborted, true);
  assert.match(browser.micStatus.textContent, /quá lâu|hết thời gian/i);
  assert.equal(browser.transcribe.disabled, false);
  assert.equal(browser.microphone.disabled, false);
  assert.equal(browser.interaction, "idle");
  hang = false;
  await browser.transcribeRecording(false);
  assert.equal(browser.input.value, "xin chào");
  assert.equal(timeoutCallback, undefined);
}
main().catch((error) => { console.error(error); process.exitCode = 1; });
