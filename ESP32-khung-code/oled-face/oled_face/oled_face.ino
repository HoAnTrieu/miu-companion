#include <Arduino.h>
#include <Wire.h>
#include <U8g2lib.h>
#include "FaceEngine.h"

// Driver SH1106 128x64 I2C; neu man hinh la SSD1306 xem README.md.
U8G2_SH1106_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);
FaceEngine face(oled);

constexpr uint8_t SDA_PIN = 21;
constexpr uint8_t SCL_PIN = 22;
constexpr Expression DEMO[] = {NORMAL, BLINK, HAPPY, SURPRISED, SLEEPY, ALERT};
uint8_t demoIndex = 0;
uint32_t lastDemo = 0;
bool oledFound = false;

void setup() {
  Serial.begin(115200);
  Wire.begin(SDA_PIN, SCL_PIN);
  Wire.setClock(100000);
  Serial.println("\nI2C scan (SDA=21, SCL=22):");
  uint8_t address = 0;
  for (uint8_t a = 1; a < 127; ++a) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      Serial.printf("Found 0x%02X\n", a);
      if (a == 0x3C || a == 0x3D) {
        address = a;
        oledFound = true;
      }
    }
  }
  if (!oledFound) {
    Serial.println("No OLED at 0x3C/0x3D. Check 3V3/GND/SDA/SCK.");
    return;
  }
  oled.setI2CAddress(address << 1); // U8g2 dung dia chi 8-bit
  oled.begin();
  face.begin(millis());
  lastDemo = millis();
  Serial.printf("OLED SH1106 started at 0x%02X. Demo running.\n", address);
}

void loop() {
  if (!oledFound) return;
  const uint32_t now = millis();
  if (now - lastDemo >= 4000) {
    lastDemo = now;
    demoIndex = (demoIndex + 1) % (sizeof(DEMO) / sizeof(DEMO[0]));
    face.setExpression(DEMO[demoIndex]);
    Serial.printf("Expression %u\n", static_cast<unsigned>(DEMO[demoIndex]));
  }
  face.update(now);
}
