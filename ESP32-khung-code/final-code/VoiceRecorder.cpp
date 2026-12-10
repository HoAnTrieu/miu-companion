#include "VoiceRecorder.h"
#include <new>
#include "ReplyPolicy.h"

bool VoiceRecorder::begin() {
  if (buffer_) return true;
  buffer_ = new (std::nothrow) VoiceBuffer;
  if (!buffer_) Serial.println("VOICE: 8-second buffer allocation FAILED");
  else Serial.printf("VOICE: reserved %u bytes; heap=%lu\n",
                     static_cast<unsigned>(VoiceBuffer::kMaxBytes),
                     static_cast<unsigned long>(ESP.getFreeHeap()));
  return buffer_ != nullptr;
}

bool VoiceRecorder::start() {
  if (!buffer_ || !buffer_->start()) return false;
  limitReached_ = false;
  uploadFailed_ = false;
  Serial.println("VOICE: capture started (8 kHz μ-law, max 8 seconds)");
  return true;
}

bool VoiceRecorder::append(const int16_t* samples, size_t count) {
  if (buffer_ && buffer_->append(samples, count)) limitReached_ = true;
  return !limitReached_;
}

void VoiceRecorder::stop(const String& host) {
  if (!buffer_) return;
  buffer_->stop();
  limitReached_ = false;
  if (!buffer_->pending()) {
    uploadFailed_ = true;
    Serial.println("VOICE: empty capture");
    return;
  }
  host_ = host;
  receivedSession_ = "";
  workerRunning_ = true;
  if (xTaskCreatePinnedToCore(uploadTask, "voice-http", 6144, this, 1, nullptr, 0) != pdPASS) {
    workerRunning_ = false;
    buffer_->release();
    uploadFailed_ = true;
    Serial.println("VOICE: could not start upload worker");
  } else {
    Serial.printf("VOICE: uploading %u compressed bytes via HTTP\n",
                  static_cast<unsigned>(buffer_->size()));
  }
}

bool VoiceRecorder::upload() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.printf("VOICE: upload Wi-Fi disconnected status=%d\n", WiFi.status());
    return false;
  }
  IPAddress ip;
  if (!ip.fromString(host_)) {
    Serial.println("VOICE: upload host is not an IP address");
    return false;
  }
  WiFiClient client;
  if (!client.connect(ip, 8091, 3000)) {
    Serial.println("VOICE: upload TCP connect failed");
    return false;
  }
  client.setTimeout(4000);
  const String header =
      "POST /api/v1/audio/live/miu-body-01/recording HTTP/1.1\r\n"
      "Host: " + host_ + "\r\nContent-Type: audio/basic\r\n"
      "Content-Length: " + String(buffer_->size()) +
      "\r\nConnection: close\r\n\r\n";
  if (client.print(header) != header.length()) {
    Serial.println("VOICE: upload HTTP headers incomplete");
    client.stop();
    return false;
  }
  const uint8_t* bytes = buffer_->data();
  for (size_t offset = 0; offset < buffer_->size();) {
    const size_t remaining = buffer_->size() - offset;
    const size_t amount = remaining < 1024 ? remaining : 1024;
    const size_t sent = client.write(bytes + offset, amount);
    if (!sent) {
      Serial.printf("VOICE: upload stopped after %u/%u bytes\n",
                    static_cast<unsigned>(offset),
                    static_cast<unsigned>(buffer_->size()));
      client.stop();
      return false;
    }
    offset += sent;
  }
  Serial.printf("VOICE: upload sent %u/%u bytes; awaiting HTTP status\n",
                static_cast<unsigned>(buffer_->size()),
                static_cast<unsigned>(buffer_->size()));
  const String status = client.readStringUntil('\n');
  String session;
  uint8_t headerCount = 0;
  for (uint8_t i = 0; i < 20 &&
       reply_policy::readHeaders(client.connected(), client.available()); ++i) {
    String line = client.readStringUntil('\n');
    line.trim();
    if (!line.length()) break;
    if (line.length() > 128) break;
    ++headerCount;
    if (line.startsWith("X-Miu-Session:")) {
      session = line.substring(14);
      session.trim();
    }
  }
  client.stop();
  Serial.printf("VOICE: HTTP response %s\n", status.c_str());
  if (!((status.startsWith("HTTP/1.1 202 ") || status.startsWith("HTTP/1.0 202 ")) &&
        reply_policy::sameSession(session.c_str(), session.c_str()))) {
    Serial.printf("VOICE: response missing session (headers=%u, id_chars=%u)\n",
                  headerCount, static_cast<unsigned>(session.length()));
    return false;
  }
  receivedSession_ = session;
  return true;
}

void VoiceRecorder::uploadTask(void* context) {
  auto* self = static_cast<VoiceRecorder*>(context);
  const bool success = self->upload();
  portENTER_CRITICAL(&self->mux_);
  self->workerSuccess_ = success;
  self->workerDone_ = true;
  portEXIT_CRITICAL(&self->mux_);
  vTaskDelete(nullptr);
}

void VoiceRecorder::update() {
  bool finished = false;
  bool success = false;
  portENTER_CRITICAL(&mux_);
  if (workerDone_) {
    finished = true;
    success = workerSuccess_;
    workerDone_ = false;
  }
  portEXIT_CRITICAL(&mux_);
  if (!finished) return;
  workerRunning_ = false;
  buffer_->release();
  if (!success) uploadFailed_ = true;
  Serial.println(success ? "VOICE: server accepted recording" :
                            "VOICE: upload failed; no transcript will be shown");
}

bool VoiceRecorder::takeUploadFailure() {
  const bool failed = uploadFailed_;
  uploadFailed_ = false;
  return failed;
}

bool VoiceRecorder::takeSession(String& session) {
  if (workerRunning_ || receivedSession_.length() != 32) return false;
  session = receivedSession_;
  receivedSession_ = "";
  return true;
}
