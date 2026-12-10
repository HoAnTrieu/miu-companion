#pragma once

#include <stdint.h>

// Pure DHT11 acceptance and cadence policy.
//
// This header depends only on <stdint.h> so it can be compiled and proven by
// static_assert in tests/test_dht11_policy without the Arduino core, the DHT
// library or any hardware. Dht11Sensor is the only production consumer.
namespace dht11_policy {

// The DHT11 needs >= 2 s between reads (datasheet + Adafruit MIN_INTERVAL).
constexpr uint32_t kIntervalMs = 2000;

// DHT11 data line. Untouched by OLED (21/22), amplifier (26/25/27), INMP441
// (32/33/35) and IR (16/17).
constexpr uint8_t kDataPin = 13;

// DHT11 datasheet measuring range is 0..50 C and 20..90 %RH. The humidity
// window is widened to 10..95 %RH so a normal dry/heated room is not rejected
// forever, while CRC-valid garbage is still refused.
constexpr float kMinTempC = 0.0f;
constexpr float kMaxTempC = 50.0f;
constexpr float kMinHumidityRh = 10.0f;
constexpr float kMaxHumidityRh = 95.0f;

// Largest finite float; anything above it is +inf. Kept constexpr so the test
// can prove NaN/inf rejection at compile time (no <cmath> in the policy).
constexpr float kFiniteLimit = 3.402823466e+38f;

// False for NaN (v != v) and for +/-infinity (comparison out of range).
constexpr bool isFinite(float value) {
  return value == value && value <= kFiniteLimit && value >= -kFiniteLimit;
}

// Accept a sample only if BOTH values are finite and inside the plausible
// DHT11 window. The all-zero pair is rejected explicitly: it is the standard
// "sensor missing / no data" signature of a CRC-valid frame, and caching 0/0
// would silently poison later MQTT payloads.
constexpr bool isPlausible(float tempC, float humidityRh) {
  if (!isFinite(tempC) || !isFinite(humidityRh)) return false;
  if (tempC < kMinTempC || tempC > kMaxTempC) return false;
  if (humidityRh < kMinHumidityRh || humidityRh > kMaxHumidityRh) return false;
  if (tempC == 0.0f && humidityRh == 0.0f) return false;
  return true;
}

// Wrap-safe "at least kIntervalMs since the last attempt" test, using the
// signed-difference idiom so millis() rollover stays correct.
constexpr bool due(uint32_t now, uint32_t lastAttemptMs) {
  return static_cast<int32_t>(now - lastAttemptMs) >=
         static_cast<int32_t>(kIntervalMs);
}

// Cache reporting state, independent of "did the last attempt succeed?".
// A sensor that succeeded once and failed afterwards still has a cached pair,
// so the status text must not claim the cache is empty.
enum class CacheState : uint8_t { Empty, Fresh, Stale };

constexpr CacheState cacheState(bool lastSuccess, uint32_t successCount) {
  if (successCount == 0) return CacheState::Empty;
  return lastSuccess ? CacheState::Fresh : CacheState::Stale;
}

}  // namespace dht11_policy
