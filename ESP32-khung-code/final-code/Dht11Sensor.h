#pragma once

#include <Arduino.h>
#include <DHT.h>

#include "Dht11Policy.h"

// Independent DHT11 temperature/humidity sensor for the envi_sense_test sketch.
//
// Wiring: module VCC -> 3.3 V, GND -> common ground, DATA -> GPIO13. The usual
// DHT11 breakout already carries the 10 kOhm pull-up, so no jumper change is
// needed; do not power the module from 5 V.
//
// Cadence: update(now) performs at most one read per dht11_policy::kIntervalMs
// (2000 ms) and is safe to call from every loop() iteration. The Adafruit DHT
// library read itself is BLOCKING: for DHT11 it holds the line low for ~20 ms,
// settles for 1 ms and then bit-bangs 40 pulses with interrupts disabled for
// part of the transfer. This class is therefore NOT a non-blocking sensor
// driver; the cadence only guarantees the blocking read happens at most once
// per 2 s.
//
// Cache safety: a sample is cached only when temperature AND humidity are both
// finite and plausible (see dht11_policy::isPlausible). On any failure the last
// valid pair is retained, the current sample is marked invalid, and the error
// status records why. Getters start at 0.0f and are only meaningful when
// isValid() (current sample) or lastSuccess() (most recent attempt) is true;
// hasCache() distinguishes "stale but real" from "never sampled".
class Dht11Sensor {
 public:
  static constexpr uint8_t DATA_PIN = dht11_policy::kDataPin;
  static constexpr uint32_t UPDATE_INTERVAL_MS = dht11_policy::kIntervalMs;

  // Error status for logging now and for a future MQTT status field.
  enum class Status : uint8_t {
    NotStarted,   // begin() not called yet
    NoSampleYet,  // started, no completed attempt
    Ok,           // last attempt produced an accepted sample
    ReadFailed,   // library returned NaN (timeout / checksum / no sensor)
    Implausible,  // values were finite but outside the DHT11 window
  };

  explicit Dht11Sensor(uint8_t pin = DATA_PIN);

  bool begin();
  void update(uint32_t now);

  // Cached values. They are 0.0f until the first accepted sample and keep the
  // last valid pair after a failure; check isValid()/lastSuccess() before
  // publishing them, and hasCache() to know whether 0.0f means "stale zero" or
  // "never sampled".
  float getTemperature() const { return temperatureC_; }
  float getHumidity() const { return humidityRh_; }

  bool isValid() const { return sampleValid_; }
  bool lastSuccess() const { return lastSuccess_; }
  // True once at least one sample was accepted since boot. A cached pair can
  // exist while isValid() and lastSuccess() are both false (stale after a
  // failed attempt); this flag separates "stale" from "never had data".
  bool hasCache() const { return successCount_ > 0; }
  Status status() const { return status_; }
  static const char *statusText(Status status);
  const char *statusText() const { return statusText(status_); }

  uint32_t lastAttemptMs() const { return lastAttemptMs_; }
  uint32_t lastSuccessMs() const { return lastSuccessMs_; }
  uint32_t successCount() const { return successCount_; }
  uint32_t failureCount() const { return failureCount_; }
  uint8_t pin() const { return pin_; }

  // Prints only cached state: never triggers a sensor read.
  void printStatus(Print &out) const;

 private:
  DHT dht_;
  uint8_t pin_;
  bool started_ = false;
  bool attempted_ = false;
  bool sampleValid_ = false;
  bool lastSuccess_ = false;
  bool warnedBeforeBegin_ = false;
  Status status_ = Status::NotStarted;
  float temperatureC_ = 0.0f;
  float humidityRh_ = 0.0f;
  uint32_t lastAttemptMs_ = 0;
  uint32_t lastSuccessMs_ = 0;
  uint32_t successCount_ = 0;
  uint32_t failureCount_ = 0;
};
