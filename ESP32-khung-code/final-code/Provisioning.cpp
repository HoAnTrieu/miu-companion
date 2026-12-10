#include "Provisioning.h"

#include <ArduinoJson.h>
#include <ESPmDNS.h>
#include <Preferences.h>
#include <WiFi.h>
#include <esp_system.h>

#include "NetworkPolicy.h"
#include "LocalProvisioning.h"

namespace {
constexpr uint32_t kRetryMs = 5000;
constexpr uint32_t kPortalDelayMs = 30000;
constexpr uint32_t kPortalLifetimeMs = 600000;
constexpr char kHostname[] = "miu";
constexpr char kSetupSsid[] = "Miu-Setup";
constexpr char kSetupPassword[] = MIU_SETUP_PASSWORD;
static_assert(sizeof(kSetupPassword) >= 9 && sizeof(kSetupPassword) <= 64,
              "Choose a provisioning password of 8 to 63 bytes in LocalProvisioning.h.");

bool optionalIp(const String& value) {
  return value.isEmpty() || miu_network_policy::validIpv4Literal(value.c_str());
}

bool load(MiuNetworkConfig& config) {
  Preferences prefs;
  if (!prefs.begin("miu_net", true)) return false;
  String saved = prefs.getString("config", "");
  prefs.end();
  JsonDocument doc;
  if (deserializeJson(doc, saved)) return false;
  config.ssid = doc["ssid"].as<String>();
  config.wifiPassword = doc["wifi_pass"].as<String>();
  config.localIp = doc["local_ip"].as<String>();
  config.gateway = doc["gateway"].as<String>();
  config.subnet = doc["subnet"].as<String>();
  config.dns = doc["dns"].as<String>();
  config.brokerIp = doc["broker_ip"].as<String>();
  config.brokerPort = doc["broker_port"] | 1883;
  config.mqttUser = doc["mqtt_user"].as<String>();
  config.mqttPassword = doc["mqtt_pass"].as<String>();
  return miu_network_policy::validSsidLength(config.ssid.length()) &&
         miu_network_policy::validWifiPasswordLength(config.wifiPassword.length()) &&
         miu_network_policy::validIpv4Literal(config.brokerIp.c_str()) &&
         miu_network_policy::validBrokerPort(config.brokerPort) &&
         config.mqttUser.length() > 0 && config.mqttUser.length() <= 40 &&
          config.mqttPassword.length() > 0 && config.mqttPassword.length() <= 80 &&
          optionalIp(config.localIp) && optionalIp(config.gateway) &&
          optionalIp(config.subnet) && optionalIp(config.dns) &&
          (config.localIp.isEmpty() == config.gateway.isEmpty()) &&
          (config.localIp.isEmpty() == config.subnet.isEmpty());
}

bool persist(const MiuNetworkConfig& config) {
  JsonDocument doc;
  doc["ssid"] = config.ssid;
  doc["wifi_pass"] = config.wifiPassword;
  doc["local_ip"] = config.localIp;
  doc["gateway"] = config.gateway;
  doc["subnet"] = config.subnet;
  doc["dns"] = config.dns;
  doc["broker_ip"] = config.brokerIp;
  doc["broker_port"] = config.brokerPort;
  doc["mqtt_user"] = config.mqttUser;
  doc["mqtt_pass"] = config.mqttPassword;
  String serialized;
  serializeJson(doc, serialized);
  Preferences prefs;
  if (!prefs.begin("miu_net", false)) return false;
  const bool saved = prefs.putString("config", serialized) == serialized.length();
  prefs.end();
  return saved;
}
}  // namespace

void MiuProvisioning::begin() {
  WiFi.onEvent([this](WiFiEvent_t event, WiFiEventInfo_t info) {
    onWiFiEvent(event, info);
  });
  WiFi.mode(WIFI_STA);
  hostname_ = kHostname;
  server_.on("/", HTTP_GET, [this]() { page(); });
  server_.on("/save", HTTP_POST, [this]() { save(); });
  server_.onNotFound([this]() { server_.send(404, "text/plain", "Not found"); });
  server_.begin();
  if (load(config_)) {
    stationAt_ = millis();
    beginStation();
  }
  else {
    Serial.println("Miu Wi-Fi: no saved configuration; starting first-use setup now");
    startPortal();
  }
}

void MiuProvisioning::onWiFiEvent(WiFiEvent_t event, WiFiEventInfo_t info) {
  if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
    lastDisconnectReason_ = static_cast<wifi_err_reason_t>(info.wifi_sta_disconnected.reason);
    ++disconnectCount_;
    Serial.printf("WIFI EVENT: disconnected reason=%u (%s) count=%lu\n",
                  static_cast<unsigned>(lastDisconnectReason_),
                  WiFi.disconnectReasonName(lastDisconnectReason_),
                  static_cast<unsigned long>(disconnectCount_));
  } else if (event == ARDUINO_EVENT_WIFI_STA_CONNECTED) {
    Serial.printf("WIFI EVENT: associated channel=%u bssid=%02X:%02X:%02X:%02X:%02X:%02X\n",
                  info.wifi_sta_connected.channel,
                  info.wifi_sta_connected.bssid[0], info.wifi_sta_connected.bssid[1],
                  info.wifi_sta_connected.bssid[2], info.wifi_sta_connected.bssid[3],
                  info.wifi_sta_connected.bssid[4], info.wifi_sta_connected.bssid[5]);
  } else if (event == ARDUINO_EVENT_WIFI_STA_GOT_IP) {
    Serial.printf("WIFI EVENT: got_ip=%s gateway=%s rssi=%ld channel=%ld\n",
                  WiFi.localIP().toString().c_str(), WiFi.gatewayIP().toString().c_str(),
                  static_cast<long>(WiFi.RSSI()), static_cast<long>(WiFi.channel()));
  }
}

bool MiuProvisioning::connected() const { return WiFi.status() == WL_CONNECTED; }

void MiuProvisioning::beginStation() {
  stationAt_ = miu_network_policy::configWindowStart(stationAt_, millis(), true);
  lastRetry_ = millis();
  WiFi.mode(portal_ ? WIFI_AP_STA : WIFI_STA);
  if (!config_.localIp.isEmpty()) {
    IPAddress ip, gateway, subnet, dns;
    if (ip.fromString(config_.localIp) && gateway.fromString(config_.gateway) &&
        subnet.fromString(config_.subnet)) {
      if (config_.dns.isEmpty()) dns = gateway;
      else dns.fromString(config_.dns);
      WiFi.config(ip, gateway, subnet, dns);
    }
  } else {
    WiFi.config(INADDR_NONE, INADDR_NONE, INADDR_NONE);
  }
  WiFi.begin(config_.ssid.c_str(), config_.wifiPassword.c_str());
}

void MiuProvisioning::printWifiStatus(const char* state) const {
  Serial.printf("WIFI_CONFIG %s %s %s\n", state, WiFi.localIP().toString().c_str(),
                config_.brokerIp.isEmpty() ? "0.0.0.0" : config_.brokerIp.c_str());
}

void MiuProvisioning::restartStation() {
  ++profileVersion_;
  if (portal_) {
    WiFi.softAPdisconnect(miu_network_policy::kStopWifiWhenClosingPortal);
    portal_ = false;
  }
  if (mdns_) {
    MDNS.end();
    mdns_ = false;
  }
  WiFi.disconnect(true, false);
  stationAt_ = millis();
  beginStation();
}

void MiuProvisioning::restoreWifi(const char* state) {
  config_ = previousConfig_;
  previousConfig_ = {};
  trialActive_ = false;
  restartStation();
  printWifiStatus(state);
}

void MiuProvisioning::wifiCommand(char* args, bool mqttConnected, bool voiceBusy) {
  if (strcmp(args, "status") == 0) {
    printWifiStatus(!trialActive_ ? "current" : (connected() && mqttConnected ? "ready" : "trying"));
    return;
  }
  if (strcmp(args, "save") == 0) {
    if (!trialActive_ || !connected() || !mqttConnected ||
        miu_network_policy::wifiTrialExpired(trialStarted_, millis(), trialEverReady_)) {
      printWifiStatus("not_ready");
    } else if (!persist(config_)) {
      printWifiStatus("save_failed");
    } else {
      trialActive_ = false;
      previousConfig_ = {};
      printWifiStatus("saved");
    }
    return;
  }
  if (voiceBusy) {
    printWifiStatus("voice_busy");
    return;
  }
  if (strcmp(args, "cancel") == 0) {
    if (trialActive_) restoreWifi("restored");
    else printWifiStatus("current");
    return;
  }
  miu_network_policy::WifiTrialFields fields{};
  if (strncmp(args, "try ", 4) != 0 || !miu_network_policy::parseWifiTrial(args + 4, fields)) {
    printWifiStatus("invalid");
    return;
  }
  if (trialActive_) {
    printWifiStatus("trial_active");
    return;
  }
  if (config_.mqttUser.isEmpty() || config_.mqttPassword.isEmpty()) {
    printWifiStatus("mqtt_missing");
    return;
  }
  previousConfig_ = config_;
  config_.ssid = fields.ssid;
  config_.wifiPassword = fields.password;
  config_.brokerIp = fields.broker;
  config_.localIp = "";
  config_.gateway = "";
  config_.subnet = "";
  config_.dns = "";
  trialActive_ = true;
  trialReady_ = false;
  trialEverReady_ = false;
  trialStarted_ = millis();
  restartStation();
  printWifiStatus("trying");
}

void MiuProvisioning::updateWifiTrial(bool mqttConnected, bool voiceBusy) {
  if (!trialActive_) return;
  if (miu_network_policy::wifiTrialExpired(trialStarted_, millis(), trialEverReady_)) {
    if (!voiceBusy) restoreWifi("timeout");
    return;
  }
  const bool ready = connected() && mqttConnected;
  if (ready == trialReady_) return;
  trialReady_ = ready;
  if (ready) trialEverReady_ = true;
  printWifiStatus(ready ? "ready" : "trying");
}

void MiuProvisioning::startPortal() {
  if (portal_) return;
  WiFi.mode(WIFI_AP_STA);
  if (!WiFi.softAP(kSetupSsid, kSetupPassword)) {
    Serial.println("Miu Wi-Fi setup AP unavailable");
    return;
  }
  portal_ = true;
  portalAt_ = millis();
  Serial.printf("Miu setup Wi-Fi: %s / http://192.168.4.1\n", kSetupSsid);
}

void MiuProvisioning::page() {
  if (!portal_) {
    String body = "{\"device\":\"" + hostname_ + "\",\"wifi\":\"" +
                  (connected() ? "connected" : "offline") + "\",\"mqtt\":\"configure via AP\"}";
    server_.send(200, "application/json", body);
    return;
  }
  server_.send(200, "text/html; charset=utf-8",
               F("<!doctype html><html lang='vi'><meta name='viewport' content='width=device-width,initial-scale=1'>"
                 "<title>Cài mạng cho Miu</title><style>body{margin:0;background:#101926;color:#f2f8ff;"
                 "font:16px system-ui}main{max-width:400px;margin:8vh auto;padding:28px;background:#203149;"
                 "border-radius:22px}h1{font-size:32px}label{display:block;margin:16px 0}input{display:block;"
                 "width:100%;box-sizing:border-box;padding:12px;border:1px solid #748499;border-radius:9px}"
                 "button{padding:13px 24px;background:#79e1d4;border:0;border-radius:9px;font-weight:700}"
                 "small{color:#bbc9da}</style><main><h1>Cho Miu vào nhà</h1>"
                 "<p>Kết nối Wi-Fi và máy chủ MQTT để Miu báo nhiệt độ.</p>"
                 "<form action='/save' method='post'>"
                 "<label>Tên Wi-Fi<input name='ssid' maxlength='32' required></label>"
                 "<label>Mật khẩu Wi-Fi<input name='wifi_pass' type='password' minlength='8' maxlength='63' required></label>"
                  "<label>IP MQTT broker<input name='broker_ip' inputmode='decimal' placeholder='192.168.1.48' required></label>"
                  "<label>Cổng MQTT<input name='broker_port' type='number' min='1' max='65535' value='1883' required></label>"
                  "<label>Tài khoản MQTT<input name='mqtt_user' maxlength='40' required></label>"
                  "<label>Mật khẩu MQTT<input name='mqtt_pass' type='password' maxlength='80' required></label>"
                  "<details><summary>IP tĩnh cho Miu (tuỳ chọn)</summary>"
                  "<label>IP Miu<input name='local_ip' inputmode='decimal' placeholder='để trống = DHCP'></label>"
                  "<label>Gateway<input name='gateway' inputmode='decimal' placeholder='192.168.1.1'></label>"
                  "<label>Subnet<input name='subnet' inputmode='decimal' value='255.255.255.0'></label>"
                  "<label>DNS<input name='dns' inputmode='decimal' placeholder='để trống = gateway'></label></details>"
                 "<button>Lưu và kết nối</button></form>"
                 "<p><small>Chỉ mở khi đang ở mạng Miu-Setup. Không nhập Groq key.</small></p></main></html>"));
}

void MiuProvisioning::save() {
  if (!portal_) {
    server_.send(403, "text/plain", "Setup only on temporary Miu AP.");
    return;
  }
  MiuNetworkConfig next;
  next.ssid = server_.arg("ssid");
  next.wifiPassword = server_.arg("wifi_pass");
  next.localIp = server_.arg("local_ip");
  next.gateway = server_.arg("gateway");
  next.subnet = server_.arg("subnet");
  next.dns = server_.arg("dns");
  next.brokerIp = server_.arg("broker_ip");
  unsigned long port = server_.arg("broker_port").toInt();
  next.brokerPort = static_cast<uint16_t>(port);
  next.mqttUser = server_.arg("mqtt_user");
  next.mqttPassword = server_.arg("mqtt_pass");
  if (!miu_network_policy::validSsidLength(next.ssid.length()) ||
      !miu_network_policy::validWifiPasswordLength(next.wifiPassword.length()) ||
      !miu_network_policy::validIpv4Literal(next.brokerIp.c_str()) ||
      !miu_network_policy::validBrokerPort(port) ||
      next.mqttUser.isEmpty() || next.mqttUser.length() > 40 ||
       next.mqttPassword.isEmpty() || next.mqttPassword.length() > 80) {
    server_.send(400, "text/plain; charset=utf-8", "Thông tin Wi-Fi/MQTT không hợp lệ.");
    return;
  }
  if (!optionalIp(next.localIp) || !optionalIp(next.gateway) ||
      !optionalIp(next.subnet) || !optionalIp(next.dns) ||
      (next.localIp.isEmpty() != next.gateway.isEmpty()) ||
      (next.localIp.isEmpty() != next.subnet.isEmpty())) {
    server_.send(400, "text/plain; charset=utf-8",
                 "IP tĩnh không hợp lệ hoặc thiếu gateway/subnet; để trống toàn bộ nếu dùng DHCP.");
    return;
  }
  if (!persist(next)) {
    server_.send(500, "text/plain; charset=utf-8", "Không lưu được cấu hình; thử lại.");
    return;
  }
  config_ = next;
  server_.send(200, "text/html; charset=utf-8",
               "<meta name='viewport' content='width=device-width'><h1>Đã lưu.</h1>"
               "<p>Miu đang kết nối Wi-Fi. Xem trạng thái tại http://" + hostname_ + ".local/</p>");
  stationAt_ = miu_network_policy::configWindowStart(stationAt_, millis(), false);
  beginStation();
}

void MiuProvisioning::update() {
  server_.handleClient();
  const uint32_t now = millis();
  const bool stationConnected = connected();
  if (wasConnected_ && !stationConnected) {
    Serial.printf("WIFI EVENT: station disconnected confirmed; count=%lu reason=%u (%s) rssi=%d\n",
                  static_cast<unsigned long>(disconnectCount_),
                  static_cast<unsigned>(lastDisconnectReason_),
                  WiFi.disconnectReasonName(lastDisconnectReason_),
                  WiFi.RSSI());
  } else if (!wasConnected_ && stationConnected) {
    Serial.printf("WIFI EVENT: station reconnected ip=%s rssi=%d channel=%ld\n",
                  WiFi.localIP().toString().c_str(), WiFi.RSSI(), static_cast<long>(WiFi.channel()));
  }
  wasConnected_ = stationConnected;
  if (stationConnected) {
    if (portal_) {
      WiFi.softAPdisconnect(miu_network_policy::kStopWifiWhenClosingPortal);
      WiFi.mode(WIFI_STA);
      portal_ = false;
    }
    if (!mdns_ && MDNS.begin(hostname_)) {
      MDNS.addService("http", "tcp", 80);
      mdns_ = true;
      Serial.printf("Miu: http://%s.local/ (%s)\n", hostname_.c_str(),
                    WiFi.localIP().toString().c_str());
    }
  } else {
    if (mdns_) { MDNS.end(); mdns_ = false; }
    if (!config_.ssid.isEmpty() && miu_network_policy::due(now, lastRetry_, kRetryMs)) {
      beginStation();
    }
    if (!trialActive_ && !portal_ && miu_network_policy::due(now, stationAt_, kPortalDelayMs)) startPortal();
    if (portal_ && miu_network_policy::due(now, portalAt_, kPortalLifetimeMs)) {
      WiFi.softAPdisconnect(miu_network_policy::kStopWifiWhenClosingPortal);
      WiFi.mode(WIFI_STA);
      portal_ = false;
      stationAt_ = now;
    }
  }
}
