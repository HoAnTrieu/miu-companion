#include <cassert>
#include <cstring>
#include "../ReplyPolicy.h"

int main() {
  using reply_policy::validBody;
  using reply_policy::sameSession;
  assert(validBody(1600, 320000));
  assert(!validBody(0, 320000));
  assert(!validBody(320001, 320000));
  assert(sameSession("0123456789abcdef0123456789abcdef",
                     "0123456789abcdef0123456789abcdef"));
  assert(!sameSession("0123456789abcdef0123456789abcdef",
                      "ffffffffffffffffffffffffffffffff"));
  assert(!sameSession("x", "x"));
  assert(reply_policy::readHeaders(false, 32));
  assert(reply_policy::readHeaders(true, 0));
  assert(!reply_policy::readHeaders(false, 0));
  // A failed connection at 7.7 s must not consume the remaining poll window.
  assert(reply_policy::pollConnectTimeout(1000, 8710, true) == 2500);
  assert(reply_policy::pollConnectTimeout(1000, 35500, true) == 500);
  assert(reply_policy::pollConnectTimeout(1000, 36000, true) == 0);
  assert(reply_policy::pollConnectTimeout(1000, 8710, false) == 0);
  assert(reply_policy::pollConnectTimeout(0xfffffff0u, 100, true) == 2500);
}
