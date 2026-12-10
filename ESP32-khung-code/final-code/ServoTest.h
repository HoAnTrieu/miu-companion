#pragma once

#include <Arduino.h>

void beginServoTest();
void handleServoCommand(const char *args);
bool applyServoTargets(int pan, int tilt, String &error);
int servoTarget(uint8_t axis);
void updateServoMotion(uint32_t now);
