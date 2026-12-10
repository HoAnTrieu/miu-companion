#include "Dht11Sensor.h"

Dht11Sensor::Dht11Sensor(uint8_t pin) : dht_(pin, DHT11), pin_(pin) {}

bool Dht11Sensor::begin() {
  if (started_) return true;
  // DHT::begin() only configures the pin (INPUT_PULLUP) and backdates the
  // library's read timer; it performs no sensor transfer and does not block.
  dht_.begin();
  started_ = true;
  status_ = Status::NoSampleYet;
  Serial.printf(
      "DHT11: begin on GPIO%u (module VCC=3.3V, GND=common); cadence >= %lu ms, "
      "first read on first update()\n",
      static_cast<unsigned>(pin_),
      static_cast<unsigned long>(UPDATE_INTERVAL_MS));
  Serial.println(
      "DHT11: note the Adafruit library read blocks ~25 ms (20 ms start pulse + "
      "bit timing); this driver is not non-blocking, it only limits the read to "
      "once per interval.");
  return true;
}

void Dht11Sensor::update(uint32_t now) {
  if (!started_) {
    if (!warnedBeforeBegin_) {
      warnedBeforeBegin_ = true;
      Serial.println("DHT11: update() called before begin(); ignored");
    }
    return;
  }

  if (attempted_ && !dht11_policy::due(now, lastAttemptMs_)) return;

  // The library keeps its own >=2 s cache, so readHumidity() right after
  // readTemperature() reuses the same physical transfer instead of reading
  // twice. On failure both calls return NaN.
  const float tempC = dht_.readTemperature(false);
  const float humidityRh = dht_.readHumidity();
  const uint32_t completedAt = millis();
  lastAttemptMs_ = completedAt;
  attempted_ = true;

  if (dht11_policy::isPlausible(tempC, humidityRh)) {
    temperatureC_ = tempC;
    humidityRh_ = humidityRh;
    sampleValid_ = true;
    lastSuccess_ = true;
    status_ = Status::Ok;
    lastSuccessMs_ = completedAt;
    ++successCount_;
    Serial.printf("DHT11: T=%.1f C  RH=%.1f %%  (GPIO%u, ok #%lu)\n",
                  static_cast<double>(temperatureC_),
                  static_cast<double>(humidityRh_),
                  static_cast<unsigned>(pin_),
                  static_cast<unsigned long>(successCount_));
    return;
  }

  // Failure: retain the last valid pair, but mark the current sample invalid
  // so a consumer can never mistake a stale value for a fresh one.
  sampleValid_ = false;
  lastSuccess_ = false;
  ++failureCount_;
  const bool finite = dht11_policy::isFinite(tempC) &&
                      dht11_policy::isFinite(humidityRh);
  status_ = finite ? Status::Implausible : Status::ReadFailed;

  if (finite) {
    Serial.printf(
        "DHT11: FAIL implausible sample T=%.1f C RH=%.1f %% rejected; keeping "
        "last valid T=%.1f C RH=%.1f %% (valid=%u, fail #%lu)\n",
        static_cast<double>(tempC), static_cast<double>(humidityRh),
        static_cast<double>(temperatureC_), static_cast<double>(humidityRh_),
        sampleValid_ ? 1u : 0u, static_cast<unsigned long>(failureCount_));
  } else {
    Serial.printf(
        "DHT11: FAIL read (NaN/timeout/checksum); keeping last valid T=%.1f C "
        "RH=%.1f %% (valid=%u, fail #%lu)\n",
        static_cast<double>(temperatureC_), static_cast<double>(humidityRh_),
        sampleValid_ ? 1u : 0u, static_cast<unsigned long>(failureCount_));
  }
  if (!hasCache()) {
    Serial.println(
        "DHT11: no accepted sample yet; getters stay at 0.0 and isValid()=0. "
        "Check 3.3V power, common GND, GPIO13 data and the pull-up.");
  }
}

const char *Dht11Sensor::statusText(Status status) {
  switch (status) {
    case Status::NotStarted:
      return "not-started";
    case Status::NoSampleYet:
      return "no-sample-yet";
    case Status::Ok:
      return "ok";
    case Status::ReadFailed:
      return "read-failed";
    case Status::Implausible:
      return "implausible";
  }
  return "unknown";
}

void Dht11Sensor::printStatus(Print &out) const {
  out.printf(
      "DHT11: GPIO%u status=%s valid=%u lastSuccess=%u hasCache=%u "
      "T=%.1f C RH=%.1f %% attempts=%lu ok=%lu fail=%lu\n",
      static_cast<unsigned>(pin_), statusText(status_),
      sampleValid_ ? 1u : 0u, lastSuccess_ ? 1u : 0u, hasCache() ? 1u : 0u,
      static_cast<double>(temperatureC_), static_cast<double>(humidityRh_),
      static_cast<unsigned long>(successCount_ + failureCount_),
      static_cast<unsigned long>(successCount_),
      static_cast<unsigned long>(failureCount_));
  // The cache is reported from successCount_, not from lastSuccess_: a failed
  // attempt after a good sample leaves isValid()/lastSuccess() false but the
  // cached pair is still real (stale), never "no valid sample cached yet".
  switch (dht11_policy::cacheState(lastSuccess_, successCount_)) {
    case dht11_policy::CacheState::Empty:
      out.printf(
          "DHT11: no valid sample cached yet (last attempt at %lu ms)\n",
          static_cast<unsigned long>(lastAttemptMs_));
      return;
    case dht11_policy::CacheState::Fresh:
      out.printf(
          "DHT11: cached sample is current; last ok at %lu ms, last attempt at "
          "%lu ms (min gap %lu ms)\n",
          static_cast<unsigned long>(lastSuccessMs_),
          static_cast<unsigned long>(lastAttemptMs_),
          static_cast<unsigned long>(UPDATE_INTERVAL_MS));
      return;
    case dht11_policy::CacheState::Stale:
      out.printf(
          "DHT11: cached sample is STALE; last ok at %lu ms, latest attempt "
          "failed at %lu ms (%s)\n",
          static_cast<unsigned long>(lastSuccessMs_),
          static_cast<unsigned long>(lastAttemptMs_), statusText(status_));
      return;
  }
}
