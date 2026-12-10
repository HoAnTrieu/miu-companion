#include "MqttTransport.h"

#include <ArduinoJson.h>
#include <esp_system.h>
#include <cstring>
#include <freertos/FreeRTOS.h>
#include <freertos/portmacro.h>

#include "NetworkPolicy.h"

namespace {
const char* kDeviceId = "miu-body-01";
const String kPrefix = "miu/v1/live/miu-body-01";

const char* mqttStateName(int state) {
  switch (state) {
    case -4: return "timeout";
    case -3: return "connection_lost";
    case -2: return "connect_failed";
    case -1: return "disconnected";
    case 0: return "connected";
    case 1: return "bad_protocol";
    case 2: return "bad_client_id";
    case 3: return "unavailable";
    case 4: return "bad_credentials";
    case 5: return "unauthorized";
    default: return "unknown";
  }
}
}

MiuMqttTransport::MiuMqttTransport(MiuProvisioning& portal)
    : portal_(portal), mqtt_(socket_) {}

void MiuMqttTransport::begin() {
  char boot[9];
  snprintf(boot, sizeof(boot), "%08lx", static_cast<unsigned long>(esp_random()));
  bootId_ = boot;
  mqtt_.setBufferSize(768);
  mqtt_.setSocketTimeout(2);
  mqtt_.setCallback([this](char* topic, uint8_t* payload, unsigned int length) {
    onMessage(topic, payload, length);
  });
  commandTopic_ = kPrefix + "/command";
  resultTopic_ = kPrefix + "/result";
  stateTopic_ = kPrefix + "/state";
}

void MiuMqttTransport::publishState(const Dht11Sensor& sensor, bool enabled, uint32_t now) {
  JsonDocument state;
  state["v"] = 1;
  state["device_id"] = kDeviceId;
  state["role"] = "combined";
  state["source"] = "live";
  state["boot_id"] = bootId_;
  state["revision"] = revision_;
  state["uptime_ms"] = now;
  state["capabilities"] = "dht11,oled,servo,ir,mic,speaker";
  JsonObject dht = state["dht"].to<JsonObject>();
  const bool fresh = enabled && sensor.isValid() && sensor.hasCache() &&
                     static_cast<uint32_t>(now - sensor.lastSuccessMs()) < 7000;
  dht["quality"] = fresh ? "valid" : sensor.hasCache() ? "stale" : "no-data";
  if (fresh) {
    dht["temperature_c"] = sensor.getTemperature();
    dht["humidity_pct"] = sensor.getHumidity();
    dht["sampled_uptime_ms"] = sensor.lastSuccessMs();
  }
  String payload;
  serializeJson(state, payload);
  mqtt_.publish(stateTopic_.c_str(), payload.c_str(), false);
}

void MiuMqttTransport::publishResult(const JsonDocument& result) {
  String payload;
  serializeJson(result, payload);
  mqtt_.publish(resultTopic_.c_str(), payload.c_str(), false);
}

void MiuMqttTransport::onMessage(char* topic, uint8_t* payload, unsigned int length) {
  if (!handler_ || String(topic) != commandTopic_ || length == 0 || length > 768) return;
  JsonDocument request;
  if (deserializeJson(request, payload, length)) return;
  JsonDocument result;
  result["v"] = 1;
  result["device_id"] = kDeviceId;
  result["id"] = request["id"];
  result["action"] = request["action"];
  result["boot_id"] = bootId_;
  result["finished_uptime_ms"] = millis();
  const uint64_t sentMs = request["sent_ms"] | 0ULL;
  const uint64_t expiresMs = request["expires_ms"] | 0ULL;
  // Gateway/Node-RED timestamps are Unix epoch milliseconds, while millis()
  // is uptime. Do not compare those unrelated clocks. Node-RED already
  // rejects expired requests; the device additionally bounds the envelope
  // lifetime and requires a coherent sent/expires pair.
  const bool envelopeValid = sentMs > 0 && expiresMs > sentMs &&
                             expiresMs - sentMs <= 10000ULL;
  if (request["v"] != 1 || request["device_id"] != kDeviceId ||
      !request["id"].is<const char*>() || !envelopeValid) {
    result["status"] = "rejected";
    result["code"] = "invalid_or_expired";
    publishResult(result);
    return;
  }
  if (cachedCommandId_ == request["id"].as<String>() && !cachedResultPayload_.isEmpty()) {
    mqtt_.publish(resultTopic_.c_str(), cachedResultPayload_.c_str(), false);
    return;
  }
  String error;
  if (handler_(request, result, error)) {
    result["status"] = "applied";
    result["code"] = "applied_locally";
  } else {
    result["status"] = "rejected";
    result["code"] = "rejected_locally";
    result["error"] = error;
  }
  publishResult(result);
  cachedCommandId_ = request["id"].as<String>();
  serializeJson(result, cachedResultPayload_);
}

void MiuMqttTransport::update(const Dht11Sensor& sensor, bool enabled,
                              bool listening, bool voiceBusy) {
  if (profileVersion_ != portal_.profileVersion()) {
    socket_.stop();
    profileVersion_ = portal_.profileVersion();
    cachedCommandId_ = "";
    cachedResultPayload_ = "";
    lastAttempt_ = millis() - 5000;
  }
  if (!portal_.connected()) {
    if (miu_network_policy::due(millis(), lastWifiUnavailableLogAt_, 5000)) {
      lastWifiUnavailableLogAt_ = millis();
      Serial.printf("NET HEALTH: Wi-Fi unavailable status=%d; MQTT=%d heap=%lu\n",
                    WiFi.status(), mqtt_.connected() ? 1 : 0,
                    static_cast<unsigned long>(ESP.getFreeHeap()));
    }
    return;
  }
  const uint32_t now = millis();
  const bool mqttNowConnected = mqtt_.connected();
  if (lastMqttState_ == 1 && !mqttNowConnected) {
    ++mqttDisconnectCount_;
    Serial.printf("MQTT EVENT: disconnected count=%lu state=%d (%s) wifi=%d rssi=%d heap=%lu\n",
                  static_cast<unsigned long>(mqttDisconnectCount_), mqtt_.state(),
                  mqttStateName(mqtt_.state()), WiFi.status(), WiFi.RSSI(),
                  static_cast<unsigned long>(ESP.getFreeHeap()));
  }
  lastMqttState_ = mqttNowConnected ? 1 : 0;
  if (!mqtt_.connected()) {
    // A failed connect blocks for seconds; never steal D4 presses or mic samples.
    if (!miu_network_policy::allowBlockingReconnect(listening, voiceBusy)) return;
    if (!miu_network_policy::due(now, lastAttempt_, 5000)) return;
    lastAttempt_ = now;
    const auto& cfg = portal_.config();
    IPAddress ip;
    if (!miu_network_policy::validIpv4Literal(cfg.brokerIp.c_str()) ||
        !ip.fromString(cfg.brokerIp) || cfg.mqttUser.isEmpty()) {
      Serial.printf("MQTT config invalid: broker=%s port=%u user=%s\n",
                    cfg.brokerIp.c_str(), cfg.brokerPort,
                    cfg.mqttUser.isEmpty() ? "empty" : "set");
      return;
    }
    mqtt_.setServer(ip, cfg.brokerPort);
    Serial.printf("MQTT connecting: broker=%s:%u user=%s local=%s\n",
                  cfg.brokerIp.c_str(), cfg.brokerPort,
                  cfg.mqttUser.isEmpty() ? "empty" : "set",
                  WiFi.localIP().toString().c_str());
    const String will = "{\"device_id\":\"miu-body-01\",\"source\":\"live\",\"online\":false}";
    if (!mqtt_.connect(kDeviceId, cfg.mqttUser.c_str(), cfg.mqttPassword.c_str(),
                       (kPrefix + "/availability").c_str(), 1, true, will.c_str())) {
      Serial.printf("MQTT connect failed: state=%d (%s)\n",
                    mqtt_.state(), mqttStateName(mqtt_.state()));
      return;
    }
    Serial.println("MQTT connected: live transport ready");
    mqtt_.subscribe(commandTopic_.c_str(), 1);
    mqtt_.publish((kPrefix + "/availability").c_str(),
                  "{\"device_id\":\"miu-body-01\",\"source\":\"live\",\"online\":true}", true);
    lastPublish_ = now - 2000;
  }
  mqtt_.loop();
  if (sensor.successCount() != lastSensorCount_) {
    lastSensorCount_ = sensor.successCount();
    ++revision_;
  }
  if (miu_network_policy::due(now, lastPublish_, 2000)) {
    lastPublish_ = now;
    publishState(sensor, enabled, now);
  }
  if (miu_network_policy::due(now, lastHealthLogAt_, 5000)) {
    lastHealthLogAt_ = now;
    Serial.printf("HEALTH: wifi=%d rssi=%d mqtt=%d mqtt_state=%d heap=%lu min_heap=%lu\n",
                  WiFi.status(), WiFi.RSSI(), mqtt_.connected() ? 1 : 0, mqtt_.state(),
                  static_cast<unsigned long>(ESP.getFreeHeap()),
                  static_cast<unsigned long>(ESP.getMinFreeHeap()));
  }
}
