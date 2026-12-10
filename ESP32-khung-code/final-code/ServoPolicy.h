#pragma once

#include <stdint.h>

namespace servo_test {
constexpr uint8_t kServo1Pin = 23;
constexpr uint8_t kServo2Pin = 14;
constexpr uint32_t kFrequencyHz = 50;
constexpr uint32_t kPeriodUs = 1000000 / kFrequencyHz;
constexpr uint8_t kResolutionBits = 14;

constexpr bool validAngle(long angle) { return angle >= 60 && angle <= 120; }
constexpr int keepUnspecified(bool provided, int previous, int requested) {
  return provided ? requested : previous;
}

// Only one axis receives a new PWM target in a given 25 ms tick.
constexpr uint8_t nextAxis(bool panPending, bool tiltPending, uint8_t lastAxis) {
  if (!panPending && !tiltPending) return 0;
  if (panPending && tiltPending) return lastAxis == 1 ? 2 : 1;
  return panPending ? 1 : 2;
}

// Nominal 1000–2000 us mapping; physical angles depend on each servo.
constexpr uint32_t pulseUs(uint32_t angle) {
  return 1000 + (angle * 1000 + 90) / 180;
}

constexpr uint32_t duty(uint32_t angle) {
  return (pulseUs(angle) * (1u << kResolutionBits) + kPeriodUs / 2) / kPeriodUs;
}
}
