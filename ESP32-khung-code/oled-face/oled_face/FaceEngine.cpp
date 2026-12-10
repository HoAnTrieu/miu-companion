#include "FaceEngine.h"
#include <Arduino.h>

void FaceEngine::begin(uint32_t now) {
  state_.begin(now);
  lastFrame_ = now;
  lastPose_ = state_.pose(now);
  draw(lastPose_);
}

void FaceEngine::setExpression(Expression expression) {
  state_.setExpression(expression, millis());
}

void FaceEngine::update(uint32_t now, bool audioPlaying) {
  state_.update(now);
  if (static_cast<uint32_t>(now - lastFrame_) < 50) return; // 20 FPS, khong delay
  lastFrame_ = now;
  const auto pose = state_.pose(now, audioPlaying);
  if (memcmp(&lastPose_, &pose, sizeof(pose)) == 0) return;
  lastPose_ = pose;
  draw(pose);
}

void FaceEngine::draw(const miu_face::Pose &pose) {
  display_.clearBuffer();
  display_.setDrawColor(1);
  const int eyeHeight[] = {pose.leftHeight, pose.rightHeight};
  for (int i = 0; i < 2; ++i) {
    const int center = 38 + 52 * i + pose.gaze / 2;
    const int height = eyeHeight[i];
    const int radius = height < 20 ? (height - 1) / 2 : 9;
    display_.drawRBox(center - 13, pose.eyeY - height / 2, 26, height, radius);
    if (height >= 16) {
      const int pupil = center + pose.gaze;
      display_.setDrawColor(0);
      display_.drawDisc(pupil, pose.eyeY + 1, 5);
      display_.setDrawColor(1);
      display_.drawDisc(pupil - 2, pose.eyeY - 1, 2);
    }
  }

  const int half = pose.mouthWidth / 2;
  if (pose.smile) {
    for (int x = -half; x <= half; ++x) {
      const int y = 51 + pose.smile * (half * half - x * x) / (half * half);
      display_.drawLine(64 + x, y, 64 + x, y + 1);
    }
  } else {
    display_.drawRBox(64 - half, 54 - pose.mouthHeight / 2,
                      pose.mouthWidth, pose.mouthHeight, (pose.mouthHeight - 1) / 2);
  }
  display_.sendBuffer();
}
