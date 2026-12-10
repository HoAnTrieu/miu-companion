#include "ServoTest.h"

#include <Arduino.h>
#include <esp_system.h>

#include "ServoPolicy.h"

namespace {
struct ServoOutput {
  uint8_t pin;
  bool attached;
  uint8_t current;
  uint8_t target;
};

constexpr uint32_t kServoStepMs = 25;
ServoOutput servo1{servo_test::kServo1Pin, false, 90, 90};
ServoOutput servo2{servo_test::kServo2Pin, false, 90, 90};
uint32_t lastStepAt = 0;
uint8_t lastAxis = 2;

// PWM stays detached until a valid movement command. On stop, drive the
// signal low; the separate 5 V servo supply stays connected.
void stop(ServoOutput &servo) {
  if (servo.attached) ledcDetach(servo.pin);
  pinMode(servo.pin, OUTPUT);
  digitalWrite(servo.pin, LOW);
  servo.attached = false;
}

bool attach(ServoOutput &servo) {
  if (!servo.attached) {
    servo.attached = ledcAttach(servo.pin, servo_test::kFrequencyHz,
                               servo_test::kResolutionBits);
  }
  return servo.attached;
}

bool setTarget(ServoOutput &servo, uint8_t angle) {
  if (!servo_test::validAngle(angle)) return false;
  servo.target = angle;
  return true;
}

bool stepToward(ServoOutput &servo) {
  if (servo.current == servo.target) return true;
  const uint8_t next = servo.current < servo.target ? servo.current + 1 : servo.current - 1;
  if (!ledcWrite(servo.pin, servo_test::duty(next))) return false;
  servo.current = next;
  return true;
}

bool readAngle(const char *&text, uint8_t &angle) {
  while (*text == ' ') ++text;
  if (*text < '0' || *text > '9') return false;
  char *end = nullptr;
  const long value = strtol(text, &end, 10);
  if (!servo_test::validAngle(value) || (*end && *end != ' ')) return false;
  text = end;
  angle = static_cast<uint8_t>(value);
  return true;
}

void printStatus() {
  const auto resetReason = esp_reset_reason();
  Serial.printf("SERVO: s1=%s s2=%s uptime_ms=%lu reset_reason=%d brownout=%u\n",
                servo1.attached ? String(servo1.target).c_str() : "off",
                servo2.attached ? String(servo2.target).c_str() : "off",
                static_cast<unsigned long>(millis()), static_cast<int>(resetReason),
                resetReason == ESP_RST_BROWNOUT ? 1u : 0u);
}
}

void beginServoTest() {
  stop(servo1);
  stop(servo2);
  Serial.print("SERVO boot: ");
  printStatus();
}

int servoTarget(uint8_t axis) {
  return axis == 1 ? servo1.target : servo2.target;
}

void handleServoCommand(const char *args) {
  if (strcmp(args, "status") == 0) {
    printStatus();
    return;
  }
  if (strcmp(args, "off") == 0) {
    stop(servo1);
    stop(servo2);
    printStatus();
    return;
  }

  const bool both = strncmp(args, "both ", 5) == 0;
  ServoOutput *first = nullptr;
  if (both || strncmp(args, "1 ", 2) == 0) first = &servo1;
  else if (strncmp(args, "2 ", 2) == 0) first = &servo2;

  if (first != nullptr) {
    const char *angles = args + (both ? 5 : 2);
    uint8_t firstAngle = 0;
    uint8_t secondAngle = 0;
    if (readAngle(angles, firstAngle) &&
        (!both || readAngle(angles, secondAngle)) && *angles == '\0') {
      // Allocate both independent PWM outputs before changing either target.
      if (attach(*first) && (!both || attach(servo2)) &&
        setTarget(*first, firstAngle) && (!both || setTarget(servo2, secondAngle))) {
        printStatus();
      } else {
        stop(*first);
        if (both) stop(servo2);
        Serial.println("ERR: servo PWM failed; affected outputs stopped");
      }
      return;
    }
  }
  Serial.println("ERR: use servo 1 <60..120> | servo 2 <60..120> | "
                 "servo both <60..120> <60..120> | servo status | servo off");
}

bool applyServoTargets(int pan, int tilt, String &error) {
  if (!servo_test::validAngle(pan) || !servo_test::validAngle(tilt)) {
    error = "Pan và tilt phải là góc nguyên từ 60–120°.";
    return false;
  }
  if (!attach(servo1) || !attach(servo2) ||
      !setTarget(servo1, static_cast<uint8_t>(pan)) ||
      !setTarget(servo2, static_cast<uint8_t>(tilt))) {
    stop(servo1);
    stop(servo2);
    error = "Servo PWM failed; affected outputs stopped.";
    return false;
  }
  return true;
}

void updateServoMotion(uint32_t now) {
  if (static_cast<uint32_t>(now - lastStepAt) < kServoStepMs) return;
  lastStepAt = now;
  if (!servo1.attached && !servo2.attached) return;
  const uint8_t axis = servo_test::nextAxis(
      servo1.attached && servo1.current != servo1.target,
      servo2.attached && servo2.current != servo2.target, lastAxis);
  if (!axis) return;
  lastAxis = axis;
  if (!stepToward(axis == 1 ? servo1 : servo2)) {
    stop(servo1);
    stop(servo2);
    Serial.println("ERR: servo PWM failed during gradual movement; outputs stopped");
  }
}
