"use strict";

const byId = (id) => document.getElementById(id);
const input = byId("message");
const microphone = byId("mic");
const micStatus = byId("mic-status");
const transcribe = byId("transcribe");
const audio = byId("audio");
const replyAudio = byId("reply-audio");
const voicePreset = byId("voice-preset");
const voicePreview = byId("voice-preview");
const voiceStatus = byId("voice-status");
const continueStory = byId("continue-story");
const voiceSettingKey = "miu.voice.v1";
let groqReady = false;
let recorder;
let recording;
let audioUrl;
let timer;
const conversation = [];
let storyContext = "";
let storyTail = "";
const head = byId("robot-head");
const miuFace = new MiuFace(byId("robot-screen"));
const expression = byId("expression");
const motionFeedback = byId("motion-feedback");
let currentDevice;
let online = false;
let routedOnce = false;
let interaction = "idle";
let utterance;
let speechRequest;
let replyAudioUrl;
const phaseLabels = {
  idle: "Đang rảnh", offline: "Mất kết nối", listening: "Đang nghe",
  thinking: "Đang suy nghĩ", speaking: "Đang nói",
};

function setPhase(phase) {
  interaction = phase;
  const visual = phase === "idle" && !online ? "offline" : phase;
  head.dataset.phase = visual;
  miuFace.setPhase(visual);
  byId("phase").textContent = phaseLabels[visual];
}

function displayDevice(device) {
  if (!device || (currentDevice?.boot_id === device.boot_id &&
      currentDevice.revision > device.revision)) return;
  currentDevice = {...currentDevice, ...device};
  const merged = currentDevice;
  const {face, servo, dht, ir} = merged;
  if (face && servo) {
    head.dataset.expression = face.expression;
    miuFace.setExpression(face.expression);
    head.style.setProperty("--pan", `${(servo.pan_angle - 90) * 1.4}deg`);
    head.style.setProperty("--tilt", `${(90 - servo.tilt_angle) * 1.2}deg`);
    const label = Array.from(expression.options).find(
      (option) => option.value === face.expression,
    )?.textContent;
    byId("robot-state").textContent = `${label} · Pan ${servo.pan_angle}° · Tilt ${servo.tilt_angle}°`;
  }
  if (Object.hasOwn(device, "dht")) {
    byId("temperature").textContent = dht ? dht.temperature_c.toFixed(1) : "—";
    byId("humidity").textContent = dht ? dht.humidity_pct : "—";
  }
  if (Object.hasOwn(device, "ir")) {
    byId("ir-value").textContent = ir ? `${ir.protocol} · ${ir.address} / ${ir.command}` : "Chưa có mã IR";
  }
}

async function request(path, options) {
  const guarded = options?.method && options.method !== "GET" ?
    {...options, headers: {...options.headers, ...globalThis.MiuAuth?.headers(options.method)}} :
    options;
  const response = await fetch(path, guarded);
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || `HTTP ${response.status}`);
    error.result = data;
    throw error;
  }
  return data;
}

function showResult(result) {
  if (!result?.id) return;
  const commandId = result.id.slice(0, 8);
  if (result.node_red_at) {
    routedOnce = true;
    byId("nodered").classList.add("active");
    trace(`${result.action} #${commandId} · Node-RED đã chuyển lệnh`);
  }
  if (result.status === "applied") {
    displayDevice(result.state);
    if (result.action === "face.set") miuFace.setExpression(result.state.face.expression, true);
    trace(`${result.action} #${commandId} · Bé đã áp dụng`);
  } else {
    trace(`${result.action} #${commandId} · ${result.error}`, true);
  }
}

async function sendCommand(action, params = {}) {
  try {
    const result = await request("/api/v1/devices/miu-body-01/commands", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({action, params}),
    });
    showResult(result);
    return result;
  } catch (error) {
    showResult(error.result);
    if (!error.result?.id) trace(`${action} · ${error.message}`, true);
    throw error;
  }
}

function trace(text, failed = false) {
  const list = byId("events");
  const line = document.createElement("li");
  line.textContent = text;
  if (failed) line.classList.add("error");
  byId("trace-empty").hidden = true;
  list.prepend(line);
  if (list.children.length > 12) list.lastElementChild.remove();
}

async function refreshLiveTelemetry() {
  const label = byId("live-status");
  const saved = byId("sample-status");
  const temperature = byId("live-temperature");
  const humidity = byId("live-humidity");
  let temperatureText = "—";
  let humidityText = "—";
  try {
    const reading = await request("/api/v1/telemetry/live/miu-body-01");
    saved.textContent = reading.sample ?
      `Mẫu lịch sử gần nhất: ${Math.floor(reading.age_ms / 1000)} giây trước · lưu tối đa mỗi phút` :
      "Chưa có mẫu nào được lưu";
    saved.dataset.freshness = "history";
    const current = reading.current;
    if (!reading.enabled) label.textContent = "Thiết bị thật chưa được bật";
    else if (!reading.online) label.textContent = "Miu thật chưa kết nối";
    else if (current?.status === "fresh" && current.sample?.quality === "valid") {
      label.textContent = "Miu thật đang trực tuyến";
      temperatureText = `${current.sample.temperature_c.toFixed(1)} °C`;
      humidityText = `${current.sample.humidity_pct} %RH`;
    } else label.textContent = current?.status === "stale" ?
      "Mẫu từ ESP32 đã cũ" : "Chưa có số đo từ ESP32";
    label.dataset.freshness = reading.online ? current?.status ?? "no-data" : "offline";
  } catch {
    saved.textContent = "Chưa đọc được dữ liệu đã lưu";
    saved.dataset.freshness = "error";
    label.textContent = "Chưa đọc được trạng thái ESP32";
    label.dataset.freshness = "error";
  }
  temperature.textContent = temperatureText;
  humidity.textContent = humidityText;
}

let liveAudioStatus = "waiting";
let liveAudioResultId = "";
let liveSpeechErrorId = "";
let firstLiveAudioPoll = true;
async function pollLiveAudio() {
  try {
    const result = await request("/api/v1/audio/live/miu-body-01");
    const initialResult = firstLiveAudioPoll;
    firstLiveAudioPoll = false;
    if (result.status === "waiting" || result.status === "recording") {
      liveAudioStatus = result.status;
      if (result.status === "recording") {
        micStatus.textContent = "ESP32 đang thu âm… Nhấn nút lần nữa để gửi lên server.";
      }
    } else if (result.status === "processing") {
      liveAudioStatus = result.status;
      setPhase("thinking");
      micStatus.textContent = "Server đang chép lời và xử lý câu hỏi…";
    } else if (result.status === "processed" && initialResult) {
      // On page load, do not replay a result from an earlier device turn.
      liveAudioStatus = "processed";
      liveAudioResultId = result.id || "";
    } else if (result.status === "processed" && liveAudioResultId !== result.id) {
      liveAudioStatus = "processed";
      liveAudioResultId = result.id || "";
      input.value = result.transcript || "";
      addMessage("Bạn", result.transcript || "", "user");
      addMessage("Miu · ESP32 thật", result.reply || "", "assistant");
      miuFace.react(result.mood || "warm");
      micStatus.textContent = `Đã xử lý: ${result.transcript || ""} · loa ESP32 đang tạo giọng…`;
      setPhase("idle");
    } else if (result.status === "processed" && result.speech_status === "error" &&
               liveSpeechErrorId !== result.id) {
      liveSpeechErrorId = result.id;
      micStatus.textContent = "Đã chép lời nhưng loa ESP32 chưa nhận được giọng đọc từ server.";
      addMessage("Lỗi phát loa ESP32", "VieNeu chưa tạo được giọng đọc cho lượt này.", "error");
    } else if (result.status === "processed" && result.speech_status === "ready" &&
               liveAudioResultId === result.id && liveSpeechErrorId !== result.id) {
      micStatus.textContent = "Giọng đọc đã sẵn sàng trên server; chưa xác minh loa ESP32 đã phát.";
    } else if (result.status === "error" && (liveAudioStatus !== "error" ||
               liveAudioResultId !== (result.id || ""))) {
      liveAudioStatus = result.status;
      liveAudioResultId = result.id || "";
      micStatus.textContent = result.error;
      addMessage("Lỗi xử lý giọng nói", result.error || "Server không xử lý được audio.", "error");
      setPhase("idle");
    }
  } catch { /* device may be offline */ }
}

byId("key-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = byId("save-key");
  const status = byId("key-status");
  button.disabled = true;
  status.textContent = "Đang mã hóa và lưu key trên server…";
  try {
    await request("/api/v1/settings/groq", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({key: byId("groq-key").value.trim()}),
    });
    byId("groq-key").value = "";
    groqReady = true;
    byId("ai-mode").textContent = "Groq · GPT-OSS 120B";
    status.textContent = "Key đã mã hóa và lưu trên ổ đĩa server; vẫn còn sau khi khởi động lại.";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

async function refresh() {
  let status;
  try {
    status = await request("/api/v1/device/state");
    groqReady = status.groq;
    online = false;
  } catch {
    online = false;
    groqReady = false;
    byId("ai-mode").textContent = "Không kết nối backend";
    byId("device-online").textContent = "Mất kết nối với lab";
    byId("body-online").textContent = "Không kết nối";
    byId("room-online").textContent = "Không kết nối";
    byId("broker").classList.remove("active");
    byId("nodered").classList.remove("active");
    byId("transport").textContent = "Không kết nối được backend lab.";
    setPhase(interaction);
    transcribe.hidden = true;
    return;
  }

  byId("ai-mode").textContent = groqReady ? "Groq · GPT-OSS 120B" : "Chưa cấu hình Groq";
  byId("device-online").textContent = "Bé đang offline";
  byId("broker").classList.toggle("active", status.mqtt);

  try {
    const inventory = await request("/api/v1/devices");
    const byDevice = Object.fromEntries(inventory.devices.map((device) => [device.id, device]));
    const real = byDevice["miu-body-01"];
    online = Boolean(real?.source === "live" && real.online);
    byId("device-online").textContent = online ? "Bé đang trực tuyến" : "Bé đang offline";
    if (online && status.device?.device_id === "miu-body-01") displayDevice(status.device);
    byId("body-online").textContent = real?.online ? "Đang trực tuyến" : "Offline";
    byId("room-online").textContent = real?.online ? "Cùng ESP32 · sẵn sàng" : "Offline";
    byId("nodered").classList.toggle("active", status.mqtt && routedOnce);
    const age = status.heartbeat_age_s;
    byId("transport").textContent = !status.mqtt ? "Backend mất kết nối broker MQTT." :
      online ? "MQTT kết nối · đang nhận heartbeat ESP32." :
      age == null ? "MQTT kết nối · chưa từng nhận heartbeat ESP32." :
      `MQTT kết nối · ESP32 không gửi heartbeat ${Math.round(age)} giây; kiểm tra Serial/Wi-Fi.`;
  } catch {
    byId("device-online").textContent = "Chưa tải được danh sách node";
    byId("body-online").textContent = "Chưa tải được";
    byId("room-online").textContent = "Chưa tải được";
    byId("nodered").classList.toggle("active", status.mqtt && routedOnce);
    byId("transport").textContent = "Backend còn kết nối; chưa tải được danh sách thiết bị.";
  }
  setPhase(interaction);
  transcribe.hidden = !groqReady || !recording;
}

document.querySelectorAll("[data-kind]").forEach((button) => {
  button.addEventListener("click", async () => {
    button.disabled = true;
    const kind = button.dataset.kind;
    try {
      await refreshLiveTelemetry();
    } catch {
      // sendCommand already displays the trace.
    } finally {
      button.disabled = false;
    }
  });
});

for (const axis of ["pan", "tilt"]) {
  const slider = byId(axis);
  slider.addEventListener("input", () => {
    byId(`${axis}-value`).textContent = `${slider.value}°`;
  });
}

function bindMotionForm(kind, getControls, label) {
  const form = byId(`${kind}-form`);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = form.querySelector("button");
    button.disabled = true;
  motionFeedback.textContent = "Đang chờ ESP32 thật xác nhận…";
    try {
      await sendCommand(`${kind}.set`, getControls());
      motionFeedback.textContent = `Bé đã áp dụng lệnh ${label}.`;
    } catch (error) {
      motionFeedback.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
}

bindMotionForm("face", () => ({expression: expression.value}), "OLED");
bindMotionForm("servo", () => ({
  pan_angle: Number(byId("pan").value), tilt_angle: Number(byId("tilt").value),
}), "Servo");

function addMessage(author, text, style = "") {
  const line = document.createElement("p");
  line.className = `message ${style}`;
  const name = document.createElement("b");
  name.textContent = author;
  const content = document.createElement("span");
  content.textContent = text;
  line.append(name, content);
  const messages = byId("messages");
  messages.append(line);
  messages.scrollTop = messages.scrollHeight;
}

document.querySelectorAll("[data-prompt]").forEach((button) => {
  button.addEventListener("click", () => {
    input.value = button.dataset.prompt;
    input.focus();
  });
});

byId("chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (interaction === "listening" || interaction === "thinking") return;
  if (input.value.trim()) {
    const message = input.value.trim();
    input.value = "";
    sendChat(message);
  }
});

continueStory.addEventListener("click", () => {
  continueStory.hidden = true;
  sendChat("Tiếp tục", {continuation: true});
});

function showVoiceStatus(message = "") {
  voiceStatus.textContent = message;
  voiceStatus.hidden = !message;
}

function stopSpeech() {
  speechRequest?.abort();
  speechRequest = undefined;
  voicePreview.disabled = false;
  if (replyAudioUrl) {
    replyAudio.pause();
    replyAudio.removeAttribute("src");
    replyAudio.load();
    replyAudio.hidden = true;
    URL.revokeObjectURL(replyAudioUrl);
    replyAudioUrl = undefined;
  }
  if (utterance) {
    utterance = undefined;
    window.speechSynthesis.cancel();
  }
  if (interaction === "speaking") setPhase("idle");
  showVoiceStatus();
}

function speakInBrowser(parts, index = 0) {
  if (!window.speechSynthesis || !window.SpeechSynthesisUtterance) {
    showVoiceStatus("VieNeu chưa phát được. Anh vẫn có thể đọc câu trả lời trong hội thoại.");
    return;
  }
  const speech = new SpeechSynthesisUtterance(parts[index]);
  speech.lang = "vi-VN";
  const voice = window.speechSynthesis.getVoices().find((item) => /^vi\b/i.test(item.lang));
  if (voice) speech.voice = voice;
  speech.onstart = () => { if (utterance === speech) setPhase("speaking"); };
  speech.onend = () => {
    if (utterance !== speech) return;
    if (index + 1 < parts.length) speakInBrowser(parts, index + 1);
    else stopSpeech();
  };
  speech.onerror = () => {
    if (utterance !== speech) return;
    stopSpeech();
    showVoiceStatus("Chưa phát được giọng tiếng Việt; xem câu trả lời trong hội thoại.");
  };
  utterance = speech;
  window.speechSynthesis.speak(speech);
}

function speechParts(reply) {
  const limit = 300;
  const rest = reply.replace(/[`*_]/g, "").replace(/(^|\s)[-•]\s+/g, "\n").trim();
  const sentences = [];
  const candidates = [];
  const boundary = /(?<!\d)[.!?…](?!\d)["”’)]?(?=\s|$)/g;
  let start = 0;
  for (const match of rest.matchAll(boundary)) {
    const end = match.index + match[0].length;
    candidates.push(rest.slice(start, end).trim());
    start = end;
  }
  if (start < rest.length) candidates.push(rest.slice(start).trim());
  for (let candidate of candidates) {
    candidate = candidate.trim();
    while (candidate.length > limit) {
      const prefix = candidate.slice(0, limit + 1);
      const clause = [...prefix.matchAll(/[,;:]\s+/g)].at(-1);
      const word = [...prefix.matchAll(/\s+/g)].at(-1);
      let end = clause?.index >= limit / 2 ? clause.index + 1 : word?.index || limit;
      if (/[\uD800-\uDBFF]$/.test(candidate.slice(0, end))) end -= 1;
      sentences.push(candidate.slice(0, end).trim());
      candidate = candidate.slice(end).trimStart();
    }
    if (candidate) sentences.push(candidate);
  }

  const chunks = [];
  let chunk = "";
  let sentenceCount = 0;
  for (const part of sentences) {
    if (chunk && chunk.length + part.length + 1 > limit) {
      chunks.push(chunk);
      chunk = "";
      sentenceCount = 0;
    }
    chunk = chunk ? `${chunk} ${part}` : part;
    if (/[.!?…]["”’)]?$/.test(part)) sentenceCount += 1;
    if (sentenceCount === 2) {
      chunks.push(chunk);
      chunk = "";
      sentenceCount = 0;
    }
  }
  if (chunk) chunks.push(chunk);
  return chunks;
}

async function fetchSpeechPart(text, voice, signal) {
  try {
    const response = await fetch("/api/tts", {
      method: "POST", headers: {"Content-Type": "application/json",
        ...globalThis.MiuAuth?.headers("POST")},
      body: JSON.stringify({text, voice}), signal,
    });
    if (!response.ok) {
      const {error} = await response.json();
      throw new Error(error);
    }
    return {wav: await response.blob()};
  } catch (error) {
    // The next part may finish while the current one is still playing.
    return {error};
  }
}

function playSpeechPart(wav, signal) {
  signal.throwIfAborted();
  const previous = replyAudioUrl;
  replyAudioUrl = URL.createObjectURL(wav);
  replyAudio.src = replyAudioUrl;
  if (previous) URL.revokeObjectURL(previous);
  replyAudio.hidden = false;

  return new Promise((resolve, reject) => {
    const events = new AbortController();
    const finish = (error) => {
      events.abort();
      signal.removeEventListener("abort", cancel);
      if (error) reject(error);
      else resolve();
    };
    const cancel = () => finish(signal.reason);
    signal.addEventListener("abort", cancel, {once: true});
    const options = {once: true, signal: events.signal};
    replyAudio.addEventListener("ended", () => finish(), options);
    replyAudio.addEventListener("error", () => finish(new Error("Không phát được bản đọc.")), options);
    replyAudio.play().catch((error) => {
      if (events.signal.aborted) return;
      if (error.name === "NotAllowedError") {
        showVoiceStatus("Bản đọc đã sẵn sàng. Bấm phát để nghe Miu.");
      } else {
        finish(error);
      }
    });
  });
}

async function speak(reply, preview = false) {
  if (!preview && !byId("voice").checked) return;
  stopSpeech();
  const parts = speechParts(reply);
  if (!parts.length) return;
  const controller = new AbortController();
  const {signal} = controller;
  const voice = voicePreset.value;
  speechRequest = controller;
  voicePreview.disabled = true;
  let index = 0;

  try {
    let next = fetchSpeechPart(parts[0], voice, signal);
    for (; index < parts.length; index += 1) {
      showVoiceStatus(parts.length === 1 ? "Miu đang tạo bản đọc…" :
        `Miu đang tạo đoạn ${index + 1}/${parts.length}…`);
      const {wav, error} = await next;
      if (signal.aborted) return;
      if (error) throw error;
      const nextPart = parts[index + 1];
      const ending = parts[index].trim();
      const pauseMs = /[.!?…]["”’)]?$/.test(ending) ? 250 :
        /[;:]$/.test(ending) ? 180 : /,$/.test(ending) ? 120 : 0;
      // The current WAV is fully synthesized before playback; prepare the next clip during playback.
      const nextReady = nextPart ? fetchSpeechPart(nextPart, voice, signal) : undefined;
      await playSpeechPart(wav, signal);
      if (pauseMs) {
        await new Promise((resolve) => {
          const timer = setTimeout(resolve, pauseMs);
          const finish = () => {
            clearTimeout(timer);
            signal.removeEventListener("abort", finish);
            resolve();
          };
          signal.addEventListener("abort", finish, {once: true});
        });
      }
      if (nextPart) next = nextReady || fetchSpeechPart(nextPart, voice, signal);
    }
  } catch (error) {
    if (signal.aborted) return;
    stopSpeech();
    if (preview) {
      showVoiceStatus(error.message || "Chưa phát được giọng đã chọn.");
    } else {
      showVoiceStatus("VieNeu chưa phát được. Miu dùng giọng của trình duyệt để đọc phần còn lại.");
      speakInBrowser(parts.slice(index));
    }
  } finally {
    if (speechRequest === controller) voicePreview.disabled = false;
  }
}

try {
  const storedPreset = localStorage.getItem(voiceSettingKey);
  if (Array.from(voicePreset.options).some(option => option.value === storedPreset)) {
    voicePreset.value = storedPreset;
  }
} catch {
  // The default remains available when the browser blocks storage.
}
voicePreset.addEventListener("change", () => {
  try {
    localStorage.setItem(voiceSettingKey, voicePreset.value);
  } catch {
    // The selected voice still applies until reload.
  }
});
voicePreview.addEventListener("click", () => {
  if (interaction === "listening" || interaction === "thinking") return;
  speak("Em đây anh. Hôm nay có chuyện gì vui không? Anh muốn kể thì kể bé nghe nha. Em nghe nè.", true);
});
replyAudio.addEventListener("playing", () => {
  if (!replyAudioUrl || replyAudio.paused) return;
  showVoiceStatus();
  setPhase("speaking");
});
replyAudio.addEventListener("pause", () => {
  if (replyAudioUrl && replyAudio.paused && interaction === "speaking") setPhase("idle");
});
replyAudio.addEventListener("ended", () => {
  if (replyAudio.ended && interaction === "speaking") setPhase("idle");
});
byId("voice").addEventListener("change", () => {
  if (!byId("voice").checked) stopSpeech();
});

async function sendChat(message, options = {}) {
  const send = byId("send");
  if (send.disabled) return;
  stopSpeech();
  addMessage("Bạn", message, "user");
  setPhase("thinking");
  send.disabled = true;
  microphone.disabled = true;
  send.textContent = "Đang gửi…";
  try {
    const response = await request("/api/chat", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({message, history: conversation,
        ...(options.continuation ? {continuation: true, story_context: storyContext, story_tail: storyTail} : {})}),
    });
    showResult(response.command);
    const names = {groq: "Miu · Groq", device: "Miu · ESP32 thật", mock: "Miu · Phản hồi mẫu"};
    addMessage(names[response.mode], response.reply);
    miuFace.react(response.reaction?.mood);
    if (response.mode === "groq") {
      if (response.story_context) storyContext = response.story_context.slice(0, 1200);
      storyTail = response.reply.slice(-600);
      continueStory.hidden = !response.continuation_available || !storyContext;
    } else {
      continueStory.hidden = true;
    }
    if (response.mode !== "mock") {
      conversation.push({role: "user", content: message},
                        {role: "assistant", content: response.reply.slice(-1000)});
      if (conversation.length > 8) conversation.splice(0, 2);
    }
    setPhase("idle");
    speak(response.reply);
  } catch (error) {
    setPhase("idle");
    addMessage("Không gửi được", error.message, "error");
  } finally {
    send.disabled = false;
    microphone.disabled = false;
    send.textContent = "Gửi";
  }
}

microphone.addEventListener("click", async () => {
  if (recorder?.state === "recording") {
    recorder.stop();
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    micStatus.textContent = "Không dùng được mic ở địa chỉ này. Mở localhost hoặc HTTPS.";
    return;
  }
  stopSpeech();
  microphone.disabled = true;
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({audio: true});
    const chunks = [];
    let failed = false;
    recording = undefined;
    transcribe.hidden = true;
    recorder = new MediaRecorder(stream);
    recorder.ondataavailable = ({data}) => { if (data.size) chunks.push(data); };
    recorder.onerror = () => {
      failed = true;
      setPhase("idle");
      micStatus.textContent = "Ghi âm bị lỗi. Hãy thử lại.";
      stream.getTracks().forEach((track) => track.stop());
    };
    recorder.onstop = () => {
      clearTimeout(timer);
      stream.getTracks().forEach((track) => track.stop());
      microphone.textContent = "Nói với bé";
      setPhase("idle");
      if (failed) return;
      recording = new Blob(chunks, {type: recorder.mimeType});
      if (!recording.size) {
        recording = undefined;
        micStatus.textContent = "Chưa có đoạn ghi âm. Hãy thử nói rồi dừng.";
        return;
      }
      if (audioUrl) URL.revokeObjectURL(audioUrl);
      audioUrl = URL.createObjectURL(recording);
      audio.src = audioUrl;
      audio.hidden = false;
      transcribe.hidden = !groqReady;
      if (groqReady) transcribeRecording(true);
      else micStatus.textContent = "Đã ghi, có thể nghe lại. Chưa có Groq key; bạn vẫn có thể gõ.";
    };
    recorder.start();
    setPhase("listening");
    microphone.textContent = "Dừng ghi";
    micStatus.textContent = "Đang ghi mic · tối đa 20 giây.";
    timer = setTimeout(() => {
      if (recorder.state === "recording") recorder.stop();
    }, 20000);
  } catch (error) {
    stream?.getTracks().forEach((track) => track.stop());
    setPhase("idle");
    micStatus.textContent = error.name === "NotAllowedError" ?
      "Mic chưa được cấp quyền. Cho phép microphone trong trình duyệt rồi thử lại." :
      "Không mở được mic. Kiểm tra thiết bị đầu vào rồi thử lại.";
  } finally {
    microphone.disabled = false;
  }
});

async function transcribeRecording(sendAutomatically) {
  if (!recording || transcribe.disabled) return;
  transcribe.disabled = true;
  microphone.disabled = true;
  setPhase("thinking");
  micStatus.textContent = "Đang gửi bản ghi tới Groq để chép lời…";
  const controller = new AbortController();
  const deadline = setTimeout(() => controller.abort(), 35000);
  try {
    const result = await request("/api/transcribe", {
      method: "POST", headers: {"Content-Type": recording.type},
      body: recording, signal: controller.signal,
    }).finally(() => clearTimeout(deadline));
    const text = result.text.slice(0, 1000);
    micStatus.textContent = `Đã nghe: ${text}`;
    if (sendAutomatically) await sendChat(text);
    else {
      input.value = text;
      input.focus();
    }
  } catch (error) {
    micStatus.textContent = controller.signal.aborted ?
      "Hết thời gian chờ chép lời. Bản ghi vẫn còn; hãy bấm Chép lời để thử lại." :
      error.message;
  } finally {
    if (interaction === "thinking") setPhase("idle");
    transcribe.disabled = false;
    microphone.disabled = false;
  }
}

transcribe.addEventListener("click", () => transcribeRecording(false));

function refreshDashboard() {
  if (!globalThis.MiuAuth?.ready) return;
  refresh();
  refreshLiveTelemetry();
  pollLiveAudio();
}
document.addEventListener("miu:authenticated", refreshDashboard);
setInterval(refreshDashboard, 4000);
setInterval(() => { if (globalThis.MiuAuth?.ready) pollLiveAudio(); }, 1000);
