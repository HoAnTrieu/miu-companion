#pragma once

#include <Arduino.h>
#include <WiFi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/portmacro.h>

#include "VoiceBuffer.h"

// Captures on the loop; its private HTTP worker only reads a frozen buffer.
class VoiceRecorder {
 public:
  bool begin();
  bool start();
  bool append(const int16_t* samples, size_t count);
  void stop(const String& host);
  void update();
  bool recording() const { return buffer_ && buffer_->recording(); }
  bool busy() const { return buffer_ && (buffer_->recording() || buffer_->pending()); }
  bool limitReached() const { return limitReached_; }
  bool takeUploadFailure();
  bool takeSession(String& session);

 private:
  static void uploadTask(void* context);
  bool upload();
  VoiceBuffer* buffer_ = nullptr;
  String host_;
  String receivedSession_;
  bool limitReached_ = false;
  bool uploadFailed_ = false;
  bool workerDone_ = false;
  bool workerSuccess_ = false;
  bool workerRunning_ = false;
  portMUX_TYPE mux_ = portMUX_INITIALIZER_UNLOCKED;
};
