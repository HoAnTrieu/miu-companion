#pragma once

#include <PubSubClient.h>
#include <WiFi.h>
#include <ArduinoJson.h>

#include "Dht11Sensor.h"
#include "Provisioning.h"

using MqttCommandHandler = bool (*)(const JsonDocument& request, JsonDocument& result, String& error);

class MiuMqttTransport {
 public:
  explicit MiuMqttTransport(MiuProvisioning& portal);
  void begin();
  void update(const Dht11Sensor& sensor, bool enabled, bool listening, bool voiceBusy);
  void setCommandHandler(MqttCommandHandler handler) { handler_ = handler; }
  bool connected() { return profileVersion_ == portal_.profileVersion() && mqtt_.connected(); }

 private:
  MiuProvisioning& portal_;
  WiFiClient socket_;
  PubSubClient mqtt_;
  String bootId_;
  uint32_t lastAttempt_ = 0;
  uint32_t lastPublish_ = 0;
  uint32_t revision_ = 0;
  uint32_t lastSensorCount_ = 0;
  MqttCommandHandler handler_ = nullptr;
  String commandTopic_;
  String resultTopic_;
  String stateTopic_;
  String cachedCommandId_;
  String cachedResultPayload_;
  int lastMqttState_ = 0;
  uint32_t mqttDisconnectCount_ = 0;
  uint32_t lastHealthLogAt_ = 0;
  uint32_t lastWifiUnavailableLogAt_ = 0;
  uint32_t profileVersion_ = 0;
  void onMessage(char* topic, uint8_t* payload, unsigned int length);
  void publishResult(const JsonDocument& result);
  void publishState(const Dht11Sensor& sensor, bool enabled, uint32_t now);
};
