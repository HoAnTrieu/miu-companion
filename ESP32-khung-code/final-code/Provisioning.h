#pragma once

#include <Arduino.h>
#include <WebServer.h>
#include <WiFi.h>

struct MiuNetworkConfig {
  String ssid;
  String wifiPassword;
  String localIp;
  String gateway;
  String subnet;
  String dns;
  String brokerIp;
  uint16_t brokerPort = 1883;
  String mqttUser;
  String mqttPassword;
};

class MiuProvisioning {
 public:
  void begin();
  void update();
  bool connected() const;
  uint32_t disconnectCount() const { return disconnectCount_; }
  uint32_t profileVersion() const { return profileVersion_; }
  void onWiFiEvent(WiFiEvent_t event, WiFiEventInfo_t info);
  const MiuNetworkConfig& config() const { return config_; }
  void wifiCommand(char* args, bool mqttConnected, bool voiceBusy);
  void updateWifiTrial(bool mqttConnected, bool voiceBusy);

 private:
  void startPortal();
  void save();
  void beginStation();
  void page();
  void restartStation();
  void restoreWifi(const char* state);
  void printWifiStatus(const char* state) const;
  MiuNetworkConfig config_;
  MiuNetworkConfig previousConfig_;
  WebServer server_{80};
  String hostname_;
  bool portal_ = false;
  bool mdns_ = false;
  uint32_t portalAt_ = 0;
  uint32_t stationAt_ = 0;
  uint32_t lastRetry_ = 0;
  bool wasConnected_ = false;
  bool trialActive_ = false;
  bool trialReady_ = false;
  bool trialEverReady_ = false;
  uint32_t trialStarted_ = 0;
  uint32_t profileVersion_ = 0;
  uint32_t disconnectCount_ = 0;
  wifi_err_reason_t lastDisconnectReason_ = WIFI_REASON_UNSPECIFIED;
};
