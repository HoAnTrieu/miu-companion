#include <cassert>
#include <string_view>
#include "../NetworkPolicy.h"

int main() {
  using miu_network_policy::allowBlockingReconnect;
  assert(allowBlockingReconnect(false, false));
  assert(!allowBlockingReconnect(true, false));
  assert(!allowBlockingReconnect(false, true));
  assert(!allowBlockingReconnect(true, true));

  char wifi[] = "192.168.137.1\tTripT Gaming Zone\t a b c d ";
  miu_network_policy::WifiTrialFields fields{};
  assert(miu_network_policy::parseWifiTrial(wifi, fields));
  assert(std::string_view(fields.broker) == "192.168.137.1");
  assert(std::string_view(fields.ssid) == "TripT Gaming Zone");
  assert(std::string_view(fields.password) == " a b c d ");
  char badBroker[] = "192.168.137.256\tTest network\tpassword";
  char shortPassword[] = "192.168.137.1\tTest network\tshort";
  char extraTab[] = "192.168.137.1\tTest network\tpass\tword";
  assert(!miu_network_policy::parseWifiTrial(badBroker, fields));
  assert(!miu_network_policy::parseWifiTrial(shortPassword, fields));
  assert(!miu_network_policy::parseWifiTrial(extraTab, fields));
  assert(!miu_network_policy::wifiTrialExpired(1000, 45999, false));
  assert(miu_network_policy::wifiTrialExpired(1000, 46000, false));
  assert(!miu_network_policy::wifiTrialExpired(1000, 46000, true));
  assert(miu_network_policy::wifiTrialExpired(1000, 181000, true));
}
