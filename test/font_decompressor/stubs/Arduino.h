#pragma once

#include <cstdint>
#include <cstring>

struct EspHostStub {
  uint32_t getFreeHeap() const { return UINT32_MAX; }
};
inline EspHostStub ESP;

inline uint32_t millis() { return 0; }
inline uint32_t micros() { return 0; }
