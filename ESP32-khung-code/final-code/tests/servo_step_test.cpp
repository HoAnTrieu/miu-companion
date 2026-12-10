#include <cassert>
#include "../ServoPolicy.h"

int main() {
  using servo_test::nextAxis;
  assert(nextAxis(true, true, 2) == 1);
  assert(nextAxis(true, true, 1) == 2);
  assert(nextAxis(false, true, 1) == 2);
  assert(nextAxis(true, false, 2) == 1);
  assert(nextAxis(false, false, 1) == 0);
  assert(servo_test::validAngle(60) && servo_test::validAngle(120));
  assert(!servo_test::validAngle(59) && !servo_test::validAngle(121));
  assert(servo_test::keepUnspecified(false, 75, 90) == 75);
  assert(servo_test::keepUnspecified(true, 75, 90) == 90);
}
