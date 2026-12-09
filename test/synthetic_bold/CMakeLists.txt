add_executable(SyntheticBoldTest
  SyntheticBoldTest.cpp
  ${REPO_ROOT}/lib/GfxRenderer/ScaledFont.cpp
  ${REPO_ROOT}/lib/GfxRenderer/GfxRenderer.cpp
  ${REPO_ROOT}/lib/GfxRenderer/FontCacheManager.cpp
  ${REPO_ROOT}/lib/EpdFont/EpdFont.cpp
  ${REPO_ROOT}/lib/EpdFont/EpdFontFamily.cpp
  ${REPO_ROOT}/lib/EpdFont/SdCardFont.cpp
  ${REPO_ROOT}/lib/EpdFont/ComplexShaper.cpp
  ${REPO_ROOT}/lib/EpdFont/FlashBlobCache.cpp
  ${OT_SHAPER_SOURCES}
  ${REPO_ROOT}/lib/EpdFont/FontDecompressor.cpp
  ${REPO_ROOT}/freeink-sdk/libs/font/FreeInkFont/src/FontAlloc.c
  ${CMAKE_CURRENT_SOURCE_DIR}/stubs/MemoryManager.cpp
  ${REPO_ROOT}/lib/InflateReader/InflateReader.cpp
  ${REPO_ROOT}/lib/uzlib/src/tinflate.c
  ${REPO_ROOT}/lib/MiniBidi/BidiUtils.cpp
  ${REPO_ROOT}/lib/MiniBidi/minibidi.c
  ${REPO_ROOT}/lib/Utf8/Utf8.cpp
  ${REPO_ROOT}/lib/Utf8/IndicReorder.cpp
  ${REPO_ROOT}/lib/Memory/BuildScratch.cpp
)
target_include_directories(SyntheticBoldTest PRIVATE
  ${CMAKE_CURRENT_SOURCE_DIR}/stubs
  ${OT_SHAPER_INCLUDE_DIR}
  ${REPO_ROOT}/freeink-sdk/libs/font/FreeInkFont/include
  ${REPO_ROOT}/freeink-sdk/libs/display/FreeInkDisplay/include
  ${REPO_ROOT}/freeink-sdk/libs/hardware/MemoryManager/include
  ${REPO_ROOT}/test/xtc_memory/stubs
  ${REPO_ROOT}/lib/GfxRenderer ${REPO_ROOT}/lib/EpdFont
  ${REPO_ROOT}/lib/Utf8 ${REPO_ROOT}/lib/MiniBidi ${REPO_ROOT}/lib/Memory
  ${REPO_ROOT}/lib/InflateReader ${REPO_ROOT}/lib/uzlib/src
)
target_link_libraries(SyntheticBoldTest PRIVATE crosspoint_test_common GTest::gtest_main)
target_compile_options(SyntheticBoldTest PRIVATE -ffunction-sections -fdata-sections)
if(APPLE)
  target_link_options(SyntheticBoldTest PRIVATE -Wl,-dead_strip)
else()
  target_link_options(SyntheticBoldTest PRIVATE -Wl,--gc-sections)
endif()
gtest_discover_tests(SyntheticBoldTest)
