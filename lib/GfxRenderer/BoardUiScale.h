#pragma once

#include <BoardConfig.h>

// Other SDK profiles also advertise UI scales; Kimchi keeps their existing layout.
#if FREEINK_DEVICE_METALIO_EINK4_PLUS
inline constexpr float KIMCHI_BOARD_UI_SCALE = BoardConfig::DEFAULT_DEVICE.uiScale;
#else
inline constexpr float KIMCHI_BOARD_UI_SCALE = 1.0f;
#endif
