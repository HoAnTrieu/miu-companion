#include "ReplyPlayer.h"
#include "ReplyPolicy.h"
#include <new>

bool ReplyPlayer::current(uint32_t generation) {
  portENTER_CRITICAL(&mux_);
  const bool match = generation == generation_;
  portEXIT_CRITICAL(&mux_);
  return match;
}

void ReplyPlayer::cancel(AudioPlayer& audio) {
  audio.stopReply();
  delete playing_;
  playing_ = nullptr;
  portENTER_CRITICAL(&mux_);
  ++generation_;
  ReplyAudio* previous = prepared_;
  prepared_ = nullptr;
  failed_ = false;
  portEXIT_CRITICAL(&mux_);
  delete previous;
}

void ReplyPlayer::start(const String& host, const String& session) {
  if (!reply_policy::sameSession(session.c_str(), session.c_str())) return;
  auto* job = new (std::nothrow) Job{this, host, session, 0};
  if (!job) { failed_ = true; return; }
  portENTER_CRITICAL(&mux_);
  job->generation = ++generation_;
  portEXIT_CRITICAL(&mux_);
  if (xTaskCreatePinnedToCore(task, "reply-http", 6144, job, 1, nullptr, 0) != pdPASS) {
    delete job;
    failed_ = true;
  }
}

ReplyAudio* ReplyPlayer::download(const Job& job) {
  IPAddress ip;
  if (!ip.fromString(job.host)) {
    Serial.println("VOICE: reply host is not an IP address");
    return nullptr;
  }
  const uint32_t started = millis();
  while (const uint32_t connectTimeout = reply_policy::pollConnectTimeout(
             started, millis(), job.owner->current(job.generation))) {
    if (WiFi.status() != WL_CONNECTED) {
      Serial.printf("VOICE: reply Wi-Fi disconnected status=%d\n", WiFi.status());
      return nullptr;
    }
    WiFiClient client;
    if (!client.connect(ip, 8091, connectTimeout)) {
      Serial.printf("VOICE: reply TCP connect failed after %lu ms; polling continues within deadline\n",
                    static_cast<unsigned long>(millis() - started));
      vTaskDelay(pdMS_TO_TICKS(600));
      continue;
    }
    client.setTimeout(3000);
    const String request =
        "GET /api/v1/audio/live/miu-body-01/device/reply/" + job.session +
        " HTTP/1.1\r\nHost: " + job.host + "\r\nConnection: close\r\n\r\n";
    if (client.print(request) != request.length()) {
      Serial.println("VOICE: reply HTTP request incomplete");
      client.stop();
      return nullptr;
    }
    const String status = client.readStringUntil('\n');
    int contentLength = -1;
    bool correctType = false;
    bool headersEnd = false;
    for (int i = 0; i < 24; ++i) {
      String line = client.readStringUntil('\n');
      if (line.length() > 256) break;
      line.trim();
      if (!line.length()) { headersEnd = true; break; }
      if (line.startsWith("Content-Length:")) contentLength = line.substring(15).toInt();
      if (line.startsWith("Content-Type:") && line.indexOf("audio/basic") >= 0) correctType = true;
    }
    if (!headersEnd) {
      Serial.printf("VOICE: reply headers incomplete, status=%s\n", status.c_str());
      client.stop();
      return nullptr;
    }
    if (status.startsWith("HTTP/1.1 202 ") || status.startsWith("HTTP/1.0 202 ")) {
      client.stop();
      vTaskDelay(pdMS_TO_TICKS(600));
      continue;
    }
    if (!(status.startsWith("HTTP/1.1 200 ") || status.startsWith("HTTP/1.0 200 ")) ||
        !correctType || !reply_policy::validBody(contentLength, ReplyAudio::kMaxBytes)) {
      Serial.printf("VOICE: reply rejected status=%s bytes=%d audio_type=%d\n",
                    status.c_str(), contentLength, correctType);
      client.stop();
      return nullptr;
    }
    Serial.printf("VOICE: reply HTTP 200 bytes=%d free_heap=%lu\n", contentLength,
                  static_cast<unsigned long>(ESP.getFreeHeap()));
    auto* reply = ReplyAudio::allocate(static_cast<size_t>(contentLength));
    if (!reply) {
      Serial.println("VOICE: reply block allocation failed");
      client.stop();
      return nullptr;
    }
    size_t received = 0;
    uint32_t lastByte = millis();
    while (received < reply->size() &&
           millis() - lastByte < 4000 && job.owner->current(job.generation)) {
      const int available = client.available();
      if (available > 0) {
        const auto span = reply->writeSpan(received);
        const size_t amount = min(static_cast<size_t>(available),
                                  min(static_cast<size_t>(1024), span.size));
        const int count = client.read(span.data, amount);
        if (count > 0) { received += static_cast<size_t>(count); lastByte = millis(); }
      } else if (!client.connected()) {
        break;
      } else {
        vTaskDelay(pdMS_TO_TICKS(5));
      }
    }
    client.stop();
    if (received != reply->size() ||
        !job.owner->current(job.generation)) {
      Serial.printf("VOICE: reply incomplete got=%u expected=%d\n",
                    static_cast<unsigned>(received), contentLength);
      delete reply;
      return nullptr;
    }
    return reply;
  }
  Serial.printf("VOICE: reply polling stopped after %lu ms (current=%d)\n",
                static_cast<unsigned long>(millis() - started),
                job.owner->current(job.generation) ? 1 : 0);
  return nullptr;
}

void ReplyPlayer::task(void* context) {
  auto* job = static_cast<Job*>(context);
  ReplyAudio* reply = download(*job);
  auto* owner = job->owner;
  portENTER_CRITICAL(&owner->mux_);
  if (job->generation == owner->generation_) {
    owner->prepared_ = reply;
    owner->failed_ = !reply;
    reply = nullptr;
  }
  portEXIT_CRITICAL(&owner->mux_);
  delete reply;
  delete job;
  vTaskDelete(nullptr);
}

void ReplyPlayer::update(AudioPlayer& audio, bool listening) {
  if (listening) return;
  if (playing_ && !audio.isPlaying()) {
    audio.stopReply();
    delete playing_;
    playing_ = nullptr;
    Serial.println("VOICE: reply finished");
  }
  if (audio.isPlaying() || playing_) return;
  portENTER_CRITICAL(&mux_);
  ReplyAudio* ready = prepared_;
  const bool failure = failed_;
  prepared_ = nullptr;
  failed_ = false;
  portEXIT_CRITICAL(&mux_);
  if (failure) {
    Serial.println("VOICE: reply unavailable or incomplete; no partial playback");
    audio.playErrorCue();
  }
  if (!ready) return;
  if (!audio.ready()) { delete ready; return; }
  playing_ = ready;
  audio.playReply(*playing_);
  Serial.printf("VOICE: playing %u complete samples\n", static_cast<unsigned>(playing_->size()));
}
