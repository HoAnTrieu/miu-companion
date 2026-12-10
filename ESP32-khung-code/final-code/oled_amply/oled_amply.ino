#include <Arduino.h>
#include <Wire.h>
#include <U8g2lib.h>
#include "../../oled-face/oled_face/FaceEngine.h"
#include "../../oled-face/oled_face/FaceEngine.cpp" // tai su dung nguyen ban, khong sua Face Engine
#include "AudioPlayer.h"

U8G2_SH1106_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);
FaceEngine face(oled);
AudioPlayer audio;

constexpr Expression DEMO[] = {NORMAL, BLINK, HAPPY, SURPRISED, SLEEPY, ALERT};
uint8_t demoIndex = 0;
uint32_t lastDemo = 0;
uint32_t startedAt = 0;
bool oledFound = false;
bool greeted = false;
bool greetingStarted = false;
// Phat 4 lan lien tuc (~16 s), nghi dung 5 s tinh tu khi ket thuc am thanh.
constexpr bool POWER_TEST_MODE = true; // doi false de quay lai demo tone + cau chao
bool loadTestStarted = false;
bool wasPlaying = false;
uint32_t finishedAt = 0;

void setup() {
  Serial.begin(115200);
  Wire.begin(21, 22);
  Wire.setClock(100000);
  Serial.println("\nI2C scan (SDA=21, SCL=22):");
  uint8_t address = 0;
  for (uint8_t a = 1; a < 127; ++a) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      Serial.printf("Found 0x%02X\n", a);
      if (a == 0x3C || a == 0x3D) { address = a; oledFound = true; }
    }
  }
  if (oledFound) {
    oled.setI2CAddress(address << 1);
    oled.begin();
    face.begin(millis());
    Serial.printf("OLED SH1106 started at 0x%02X\n", address);
  } else {
    Serial.println("OLED not found; audio test continues.");
  }
  if (audio.begin()) Serial.println("I2S ready: BCLK=26, LRC=25, DIN=27");
  else Serial.println("I2S initialization FAILED");
  startedAt = lastDemo = millis();
  if (POWER_TEST_MODE) Serial.println("Power test: speech ~16 s, pause 5 s, repeat.");
  else Serial.println("Demo: tone then Vietnamese greeting. Serial 't' = tone, 'g' = greeting.");
}

void loop() {
  const uint32_t now = millis();
  if (oledFound) {
    if (now - lastDemo >= 4000) {
      lastDemo = now;
      demoIndex = (demoIndex + 1) % (sizeof(DEMO) / sizeof(DEMO[0]));
      face.setExpression(DEMO[demoIndex]);
      Serial.printf("Expression %u\n", static_cast<unsigned>(DEMO[demoIndex]));
    }
    face.update(now);
  }
  if (POWER_TEST_MODE) {
    if (!loadTestStarted && now - startedAt >= 1500 && audio.ready()) {
      audio.playLoadTest();
      loadTestStarted = true;
      Serial.println("Speech ON");
    }
    audio.update();
    if (wasPlaying && !audio.isPlaying()) {
      finishedAt = millis();
      Serial.println("Speech OFF; pause 5 s");
    }
    wasPlaying = audio.isPlaying();
    if (loadTestStarted && !audio.isPlaying() && millis() - finishedAt >= 5000) {
      audio.playLoadTest();
      wasPlaying = audio.isPlaying();
      Serial.println("Speech ON");
    }
  } else {
    if (!greeted && now - startedAt >= 1500 && audio.ready()) {
      audio.playTone();
      greeted = true;
      Serial.println("Playing test tone");
    }
    if (Serial.available()) {
      char command = Serial.read();
      if (command == 't') { audio.playTone(); Serial.println("Playing test tone"); }
      if (command == 'g') { audio.playGreeting(); Serial.println("Playing greeting"); }
    }
    if (greeted && !greetingStarted && !audio.isPlaying() && now - startedAt >= 2800) {
      audio.playGreeting();
      greetingStarted = true;
      Serial.println("Playing greeting");
    }
    audio.update();
  }
}
