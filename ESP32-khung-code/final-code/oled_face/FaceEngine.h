#pragma once

#include <U8g2lib.h>
#include "FaceState.h"

class FaceEngine {
 public:
  explicit FaceEngine(U8G2 &display) : display_(display) {}
  void begin(uint32_t now);
  void update(uint32_t now, bool audioPlaying = false);
  void setExpression(Expression expression);
  bool applyCommand(const char *command, uint32_t now) {
    return state_.applyCommand(command, now);
  }
  Expression expression() const { return state_.expression(); }

 private:
  U8G2 &display_;
  FaceState state_;
  uint32_t lastFrame_ = 0;
  miu_face::Pose lastPose_{};
  void draw(const miu_face::Pose &pose);
};
