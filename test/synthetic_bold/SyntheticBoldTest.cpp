#include <BoardConfig.h>
#include <EpdFontFamily.h>
#include <FontCacheManager.h>
#include <FontDecompressor.h>
#include <GfxRenderer.h>
#include <GlyphBitmap.h>
#include <ScaledFont.h>
#include <SdCardFont.h>
#include <ShapingTokens.h>
#include <Utf8.h>
#include <builtinFonts/kimchi_batang_14_regular.h>
#include <builtinFonts/kimchi_ui_10_regular.h>
#include <gtest/gtest.h>

#include <algorithm>
#include <array>
#include <cstring>
#include <thread>
#include <vector>

#include "test/xtc_memory/BinaryFixture.h"

namespace {
using Style = EpdFontFamily::Style;
constexpr Style R = EpdFontFamily::REGULAR;
constexpr Style B = EpdFontFamily::BOLD;
constexpr Style I = EpdFontFamily::ITALIC;
constexpr Style BI = EpdFontFamily::BOLD_ITALIC;
constexpr uint8_t MONO[] = {0xFC};        // six on pixels, 3 x 2
constexpr uint8_t GRAY[] = {0xD8, 0x6C};  // [3,1,2], [0,1,2]; last two padding samples unused
constexpr EpdGlyph GLYPHS[] = {{0, 0, 24, 0, 0, 0, 0},
                               {3, 2, 56, 0, 2, 1, 0},
                               {3, 2, 56, 0, 2, 1, 0},
                               {3, 2, 56, 0, 2, 1, 0},
                               {1, 1, 0, 0, 4, 1, 0}};
constexpr EpdUnicodeInterval INTERVALS[] = {{' ', ' ', 0}, {'A', 'C', 1}, {0x301, 0x301, 4}};
constexpr auto data(bool gray = false) {
  EpdFontData d{};
  d.bitmap = gray ? GRAY : MONO;
  d.glyph = GLYPHS;
  d.intervals = INTERVALS;
  d.intervalCount = std::size(INTERVALS);
  d.advanceY = 6;
  d.ascender = 4;
  d.is2Bit = gray;
  return d;
}

bool pixel(const HalDisplay& display, GfxRenderer::Orientation orientation, int x, int y) {
  int px = x, py = y;
  switch (orientation) {
    case GfxRenderer::Portrait:
      px = y;
      py = display.getDisplayHeight() - 1 - x;
      break;
    case GfxRenderer::PortraitInverted:
      px = display.getDisplayWidth() - 1 - y;
      py = x;
      break;
    case GfxRenderer::LandscapeClockwise:
      px = display.getDisplayWidth() - 1 - x;
      py = display.getDisplayHeight() - 1 - y;
      break;
    case GfxRenderer::LandscapeCounterClockwise:
      break;
  }
  return (display.pixels[py * display.getDisplayWidthBytes() + px / 8] & (0x80 >> (px % 8))) != 0;
}

std::vector<uint8_t> cpfont(const uint8_t mask) {
  using binary_fixture::append;
  using binary_fixture::put;
  uint8_t count = 0;
  for (unsigned i = 0; i < 4; ++i) count += (mask >> i) & 1;
  std::vector<uint8_t> bytes(32 + count * 32, 0);
  std::memcpy(bytes.data(), "CPFONT\0\0", 8);
  put(bytes, 8, CPFONT_VERSION, 2);
  bytes[12] = count;
  uint8_t toc = 0;
  for (uint8_t style = 0; style < 4; ++style) {
    if (!(mask & (1u << style))) continue;
    const size_t offset = 32 + toc++ * 32;
    put(bytes, offset, style, 1);
    put(bytes, offset + 4, std::size(INTERVALS), 4);
    put(bytes, offset + 8, std::size(GLYPHS), 4);
    put(bytes, offset + 12, 6, 1);
    put(bytes, offset + 13, 4, 2);
    put(bytes, offset + 24, bytes.size(), 4);
    for (const auto& interval : INTERVALS) append(bytes, interval);
    for (const auto& glyph : GLYPHS) append(bytes, glyph);
    bytes.push_back(MONO[0]);
  }
  return bytes;
}

class SyntheticBoldTest : public testing::Test {
 protected:
  HalDisplay panel;
  GfxRenderer renderer{panel};
  EpdFontData regularData = data();
  EpdFontData boldData = data();
  EpdFont regular{&regularData}, bold{&boldData};
  void SetUp() override {
    storage_test::reset();
    renderer.begin();
    renderer.insertFont(1, EpdFontFamily(6, &regular));
    renderer.insertFont(2, EpdFontFamily(6, &regular, &bold));
    renderer.insertFont(3, EpdFontFamily(6, &regular, nullptr, &regular));
    renderer.insertFont(4, EpdFontFamily(6, &regular, &regular));
  }
};
}  // namespace

TEST(PlusKimchiReader, ScaledUiRetainsHangulAndPhysicalPagesDoNotRescaleTouches) {
  HalDisplay panel;
  panel.width = 1216;
  panel.height = 684;
  panel.stride = 152;
  GfxRenderer renderer(panel);
  BoardConfig::ACTIVE.uiScale = 1.5f;
  renderer.begin();
  BoardConfig::ACTIVE.uiScale = 1.0f;

  ScaledFont scaled;
  ASSERT_TRUE(scaled.init(renderer, kimchi_ui_10_regular, renderer.uiScale()));
  const EpdFontFamily ui(15, scaled.font());
  renderer.insertFont(7, ui);
  // Returning from an SD font to the registered built-in must not need another scaled face.
  renderer.removeFont(7);
  renderer.insertFont(7, ui);
  const auto& restored = renderer.getFontMap().at(7);
  ASSERT_TRUE(restored.hasCodepoint(0xD55C));
  EXPECT_TRUE(restored.needsSyntheticBold(B));
  EpdGlyph scratch;
  uint32_t index;
  const auto* glyph = scaled.font()->getGlyph(0xD55C, scratch, &index);
  ASSERT_NE(glyph, nullptr);
  const GlyphBitmapSource source{scaled.font()->data, index};
  const auto* first = renderer.getGlyphBitmap(source, glyph);
  ASSERT_NE(first, nullptr);
  EXPECT_TRUE(std::any_of(first, first + glyph->dataLength, [](uint8_t v) { return v != 0; }));
  EXPECT_EQ(renderer.getGlyphBitmap(source, glyph), first);

  for (auto o : {GfxRenderer::Portrait, GfxRenderer::PortraitInverted, GfxRenderer::LandscapeClockwise,
                 GfxRenderer::LandscapeCounterClockwise}) {
    renderer.setOrientation(o);
    const bool portrait = o == GfxRenderer::Portrait || o == GfxRenderer::PortraitInverted;
    EXPECT_EQ(renderer.getScreenWidth(), portrait ? 456 : 811);
    EXPECT_EQ(renderer.getScreenHeight(), portrait ? 811 : 456);
    int x, y, tx, ty;
    renderer.tapToLogical(0.0f, 1.0f, x, y);
    EXPECT_GE(x, 0);
    EXPECT_LT(x, renderer.getScreenWidth());
    EXPECT_GE(y, 0);
    EXPECT_LT(y, renderer.getScreenHeight());
    const GfxRenderer::PhysicalScope page(renderer);
    EXPECT_EQ(renderer.getScreenWidth(), portrait ? 684 : 1216);
    EXPECT_EQ(renderer.getScreenHeight(), portrait ? 1216 : 684);
    int parallelWidth = 0;
    std::thread layout([&] { parallelWidth = renderer.getScreenWidth(); });
    layout.join();
    EXPECT_EQ(parallelWidth, portrait ? 456 : 811);
    renderer.tapToLogical(0.0f, 1.0f, tx, ty);
    EXPECT_EQ(tx, x);
    EXPECT_EQ(ty, y);
  }
}

TEST_F(SyntheticBoldTest, RealBoldAndAliasesAndOverlayBitsUseTheCorrectPolicy) {
  const auto& fonts = renderer.getFontMap();
  for (uint8_t overlay : {0u, 4u, 8u, 16u, 32u, 64u}) {
    EXPECT_TRUE(fonts.at(1).needsSyntheticBold(static_cast<Style>(B | overlay)));
    EXPECT_TRUE(fonts.at(3).needsSyntheticBold(static_cast<Style>(BI | overlay)));
    EXPECT_TRUE(fonts.at(4).needsSyntheticBold(static_cast<Style>(B | overlay)));
    EXPECT_FALSE(fonts.at(2).needsSyntheticBold(static_cast<Style>(B | overlay)));
    EXPECT_FALSE(fonts.at(2).needsSyntheticBold(static_cast<Style>(BI | overlay)));
  }
  EXPECT_FALSE(fonts.at(1).needsSyntheticBold(R));
  EXPECT_FALSE(fonts.at(1).needsSyntheticBold(I));
}

TEST_F(SyntheticBoldTest, AdvancesAndBoundsFollowActualMonochromeRenderingInEveryOrientation) {
  EXPECT_EQ(renderer.getTextAdvanceX(1, "ABC", R), 12);
  EXPECT_EQ(renderer.getTextAdvanceX(1, "ABC", B), 15);
  EXPECT_EQ(renderer.getTextWidth(1, "ABC", R), 11);
  EXPECT_EQ(renderer.getTextWidth(1, "ABC", B), 14);
  EXPECT_EQ(renderer.getTextAdvanceX(1,
                                     "A\xCC\x81"
                                     "B",
                                     B),
            10);
  EXPECT_EQ(renderer.getTextAdvanceX(1, "", B), 0);
  EXPECT_EQ(renderer.getTextAdvanceX(1, nullptr, B), 0);
  for (int o = 0; o < 4; ++o) {
    const auto orientation = static_cast<GfxRenderer::Orientation>(o);
    renderer.setOrientation(orientation);
    renderer.clearScreen();
    renderer.drawText(1, 10, 10, "ABC", true, B);
    for (int x = 9; x < 27; ++x) {
      const bool ink = (x >= 10 && x < 14) || (x >= 15 && x < 19) || (x >= 20 && x < 24);
      EXPECT_EQ(!pixel(panel, orientation, x, 12), ink) << o << ":" << x;
    }
  }
}

TEST_F(SyntheticBoldTest, ScaledInitialAddsOneOutputPixelOnlyForMissingBold) {
  renderer.setOrientation(GfxRenderer::LandscapeCounterClockwise);
  for (const int id : {1, 2}) {
    for (const auto style : {R, B}) {
      const bool synthetic = id == 1 && style == B;
      renderer.clearScreen();
      int32_t advance = 0;
      int top = 0;
      ASSERT_TRUE(renderer.getCodepointMetrics(id, 'A', style, advance, top, 512));
      EXPECT_EQ(fp4::toPixel(advance), 7 + synthetic);
      EXPECT_EQ(renderer.drawScaledCodepoint(id, 'A', style, 10, 15, 512), fp4::toPixel(advance));
      EXPECT_FALSE(pixel(panel, renderer.getOrientation(), 15, 12));
      EXPECT_EQ(!pixel(panel, renderer.getOrientation(), 16, 12), synthetic);
    }
  }
}

TEST_F(SyntheticBoldTest, RotatedTextExpandsAndAdvancesAlongItsOwnBaseline) {
  renderer.setOrientation(GfxRenderer::LandscapeCounterClockwise);
  renderer.clearScreen();
  renderer.drawTextRotated90CW(1, 10, 40, "AB", true, B);
  for (int y = 28; y < 43; ++y) {
    const bool ink = (y >= 37 && y <= 40) || (y >= 32 && y <= 35);
    EXPECT_EQ(!pixel(panel, renderer.getOrientation(), 12, y), ink) << y;
  }
}

TEST_F(SyntheticBoldTest, RealBoldIsNotExpandedAndMixedStyleCursorUsesMeasuredAdvance) {
  EXPECT_EQ(renderer.getTextAdvanceX(2, "AB", B), renderer.getTextAdvanceX(1, "AB", R));
  renderer.setOrientation(GfxRenderer::LandscapeCounterClockwise);
  renderer.clearScreen();
  renderer.drawText(1, 10, 10, "AB", true, B);
  const int next = 10 + renderer.getTextAdvanceX(1, "AB", B);
  renderer.drawText(2, next, 10, "C", true, B);
  EXPECT_EQ(next, 20);
  EXPECT_FALSE(pixel(panel, renderer.getOrientation(), 22, 12));
  EXPECT_TRUE(pixel(panel, renderer.getOrientation(), 23, 12));
}

TEST_F(SyntheticBoldTest, StripCullingIncludesTheSyntheticColumnAtABandBoundary) {
  renderer.setOrientation(GfxRenderer::Portrait);
  // Glyph at logical x10..12 occupies physical rows469..467. Only its
  // synthetic x13 column reaches physical row466.
  std::array<uint8_t, 100> strip;
  strip.fill(0xFF);
  renderer.beginStripTarget(strip.data(), 466, 1);
  renderer.drawText(1, 10, 10, "A", true, B);
  renderer.endStripTarget();
  EXPECT_EQ(strip[12 / 8] & (0x80 >> (12 % 8)), 0);
  EXPECT_EQ(strip[13 / 8] & (0x80 >> (13 % 8)), 0);
}

TEST_F(SyntheticBoldTest, SdAdvanceTableMeasurementDoesNotReloadBitmapsForSyntheticBold) {
  storage_test::files["font"] = cpfont(1);
  SdCardFont sd;
  ASSERT_TRUE(sd.load("font"));
  renderer.registerSdCardFont(100, &sd);
  renderer.insertFont(100, EpdFontFamily(6, sd.getEpdFont()));
  ASSERT_EQ(sd.buildAdvanceTable("AB", 2), 0);
  const size_t reads = storage_test::reads;
  EXPECT_EQ(renderer.getTextAdvanceX(100, "AB", B), 10);
  EXPECT_EQ(storage_test::reads, reads);
  renderer.removeFont(100);
}

TEST_F(SyntheticBoldTest, GrayCoverageIsMergedBeforeSelectingTheTwoPlanes) {
  EpdFontData grayData = data(true);
  EpdFont font(&grayData);
  renderer.insertFont(5, EpdFontFamily(6, &font));
  renderer.setOrientation(GfxRenderer::LandscapeCounterClockwise);
  // First source row [black, light, dark] becomes [black, black, dark, dark].
  for (auto mode : {GfxRenderer::BW, GfxRenderer::GRAYSCALE_LSB, GfxRenderer::GRAYSCALE_MSB}) {
    renderer.setRenderMode(mode);
    renderer.clearScreen(mode == GfxRenderer::BW ? 0xFF : 0);
    renderer.drawText(5, 10, 10, "A", true, B);
    for (int x = 0; x < 4; ++x) {
      const bool bit = pixel(panel, renderer.getOrientation(), 10 + x, 12);
      EXPECT_EQ(bit, mode == GfxRenderer::BW ? false : x >= 2) << mode << ":" << x;
    }
  }
}

TEST_F(SyntheticBoldTest, PairedGrayPlanesMergeClippedBoldCoverageBeforeEncoding) {
  // Source [light, dark, black] widens to [light, dark, black, black].
  const uint8_t bitmap[] = {0x6C};
  for (bool absolute : {false, true}) {
    uint8_t lsb = absolute ? 0xFF : 0, msb = lsb;
    const glyphBitmap::Target target{&lsb, 8, 1, 0, 1, {0, 0, 1, 0, 0, 1}};
    glyphBitmap::drawGrayPair(bitmap, 3, 1, true, absolute, true, target, &msb, {0, 0, 4, 1}, true);
    EXPECT_EQ(lsb, absolute ? 0x0F : 0x40);
    EXPECT_EQ(msb, absolute ? 0x0F : 0xC0);
    // Only the synthetic column survives. It must sample its clipped neighbour, not the padding bits.
    lsb = msb = 0xFF;
    glyphBitmap::drawGrayPair(bitmap, 3, 1, true, true, true, target, &msb, {3, 0, 4, 1}, true);
    EXPECT_EQ(lsb, 0xEF);
    EXPECT_EQ(msb, 0xEF);
  }
}

TEST_F(SyntheticBoldTest, LaidOutGlyphsKeepTheirShapedAdvanceOffsetAndZeroAdvance) {
  const auto token = shaping::glyphToken(1);
  const EpdUnicodeInterval tokens[] = {{token, token, 1}};
  auto d = data();
  d.intervals = tokens;
  d.intervalCount = 1;
  EpdFont face(&d);
  renderer.insertFont(5, EpdFontFamily(6, &face));
  char display[32]{};
  char* out = display;
  for (auto cp : {shaping::advanceToken(6 * 16), token, shaping::advanceToken(0), shaping::offsetToken(2, 1), token}) {
    out = utf8AppendCodepoint(out, cp);
  }
  const GfxRenderer::LaidOutText word{"word", display};
  EXPECT_EQ(renderer.getTextAdvanceX(5, word, B, 3), 7);  // no tracking between shaped glyphs
  renderer.setOrientation(GfxRenderer::LandscapeCounterClockwise);
  renderer.clearScreen();
  renderer.drawText(5, 10, 10, word, true, B, BidiUtils::BidiBaseDir::AUTO, 3);
  for (int x = 9; x < 24; ++x) {
    EXPECT_EQ(!pixel(panel, renderer.getOrientation(), x, 13), (x >= 10 && x < 14) || (x >= 19 && x < 23));
  }
}

TEST_F(SyntheticBoldTest, RemovingFontsRelinksOnlyRegisteredBookFallbacks) {
  const auto& fonts = renderer.getFontMap();
  renderer.setGlyphFallbackFont(1, 2);
  ASSERT_TRUE(fonts.at(1).hasGlyphFallback());
  renderer.removeFont(2);
  EXPECT_FALSE(fonts.at(1).hasGlyphFallback());
  renderer.insertFont(2, EpdFontFamily(6, &regular, &bold));
  EXPECT_TRUE(fonts.at(1).hasGlyphFallback());
  renderer.removeFont(1);
  renderer.insertFont(1, EpdFontFamily(6, &regular));
  EXPECT_FALSE(fonts.at(1).hasGlyphFallback());
}

TEST_F(SyntheticBoldTest, SdGlyphFallbackUsesItsOwnRealBoldFaceForMetricsAndInk) {
  storage_test::files["font"] = cpfont(1);
  SdCardFont sd;
  ASSERT_TRUE(sd.load("font"));
  const EpdUnicodeInterval intervals[] = {{'D', 'D', 0}};
  const EpdBuiltinGlyph compact[] = {{3, 2, 56, 0, 2, 0}};
  const uint8_t bitmap[] = {0xBC};  // 101, 111: not a solid rectangle
  auto d = withBuiltinGlyphs(data(), compact);
  d.bitmap = bitmap;
  d.glyph = nullptr;
  d.intervals = intervals;
  d.intervalCount = 1;
  EpdFont boldFallback(&d);
  EpdFontFamily fallback(6, &regular, &boldFallback);
  EpdFontFamily primary(6, sd.getEpdFont());
  primary.setGlyphFallback(&fallback);
  renderer.registerSdCardFont(100, &sd);
  renderer.insertFont(100, primary);
  ASSERT_EQ(sd.buildAdvanceTable("A", 1), 0);
  const auto reads = storage_test::reads;
  EXPECT_EQ(renderer.getTextAdvanceX(100, "AD?A", B), 14);
  EXPECT_EQ(storage_test::reads, reads);
  EXPECT_EQ(renderer.getTextWidth(100, "AD?A", B), 13);
  renderer.setOrientation(GfxRenderer::LandscapeCounterClockwise);
  renderer.clearScreen();
  renderer.drawText(100, 10, 10, "AD?A", true, B);
  for (int x = 9; x < 25; ++x) {
    EXPECT_EQ(!pixel(panel, renderer.getOrientation(), x, 12),
              (x >= 10 && x < 14) || (x == 15 || x == 17) || (x >= 19 && x < 23));
  }
  int32_t advance;
  int top;
  ASSERT_TRUE(renderer.getCodepointMetrics(100, 'D', B, advance, top));
  EXPECT_EQ(fp4::toPixel(advance), 4);
  EXPECT_EQ(renderer.drawScaledCodepoint(100, 'D', B, 0, 10, 256), 4);
  renderer.removeFont(100);
}

TEST_F(SyntheticBoldTest, TwoBitRasterMatchesPixelPathWithRuntimeGeometryAndStripClipping) {
  EpdFontData grayData = data(true);
  EpdFont font(&grayData);
  renderer.insertFont(5, EpdFontFamily(6, &font));
  constexpr uint8_t RAW[] = {3, 1, 2, 0, 1, 2};
  for (bool alternateGeometry : {false, true}) {
    panel.width = alternateGeometry ? 641 : HalDisplay::DISPLAY_WIDTH;
    panel.height = alternateGeometry ? 383 : HalDisplay::DISPLAY_HEIGHT;
    panel.stride = alternateGeometry ? 84 : HalDisplay::DISPLAY_WIDTH_BYTES;
    renderer.begin();
    for (int o = 0; o < 4; ++o) {
      renderer.setOrientation(static_cast<GfxRenderer::Orientation>(o));
      const int xs[] = {-2, 0, 10, renderer.getScreenWidth() - 4, renderer.getScreenWidth() - 2};
      const int ys[] = {-3, 0, 17, renderer.getScreenHeight() - 3};
      for (bool bold : {false, true}) {
        for (bool black : {false, true}) {
          for (auto mode : {GfxRenderer::BW, GfxRenderer::GRAYSCALE_LSB, GfxRenderer::GRAYSCALE_MSB}) {
            SCOPED_TRACE(testing::Message()
                         << alternateGeometry << ":" << o << ":" << bold << ":" << black << ":" << mode);
            renderer.setRenderMode(mode);
            const uint8_t initial = mode == GfxRenderer::BW && black ? 0xFF : 0;
            const auto renderText = [&]() {
              for (int x : xs)
                for (int y : ys) renderer.drawText(5, x, y, "A", black, bold ? B : R);
            };
            panel.pixels.fill(0xA5);
            renderer.clearScreen(initial);
            // Independent reference through the unchanged general pixel path.
            for (int x : xs)
              for (int y : ys)
                for (int gy = 0; gy < 2; ++gy) {
                  uint8_t previous = 0;
                  for (int gx = 0; gx < (bold ? 4 : 3); ++gx) {
                    const uint8_t raw = gx < 3 ? RAW[gy * 3 + gx] : 0;
                    const uint8_t merged = bold ? std::max(raw, previous) : raw;
                    previous = raw;
                    const bool paint =
                        mode == GfxRenderer::BW
                            ? merged != 0
                            : (mode == GfxRenderer::GRAYSCALE_LSB ? merged == 2 : merged == 1 || merged == 2);
                    if (paint) renderer.drawPixel(x + gx, y + 2 + gy, mode == GfxRenderer::BW ? black : false);
                  }
                }
            const auto expected = panel.pixels;
            panel.pixels.fill(0xA5);
            renderer.clearScreen(initial);
            renderText();
            EXPECT_EQ(panel.pixels, expected);

            int bandY = 19;
            if (o == GfxRenderer::Portrait) bandY = panel.height - 1 - 12;
            if (o == GfxRenderer::PortraitInverted) bandY = 12;
            if (o == GfxRenderer::LandscapeClockwise) bandY = panel.height - 1 - 19;
            for (int rows : {static_cast<int>(panel.height), 1}) {
              const int y0 = rows == 1 ? bandY : 0;
              const size_t size = static_cast<size_t>(panel.stride) * rows;
              std::vector<uint8_t> strip(size + 32, 0xA5);
              panel.pixels.fill(0xA5);
              const auto bw = panel.pixels;
              renderer.beginStripTarget(strip.data() + 16, y0, rows);
              renderer.clearScreen(initial);
              renderText();
              renderer.endStripTarget();
              EXPECT_TRUE(std::equal(strip.begin() + 16, strip.begin() + 16 + size,
                                     expected.begin() + static_cast<size_t>(y0) * panel.stride));
              EXPECT_EQ(panel.pixels, bw);
              EXPECT_TRUE(std::all_of(strip.begin(), strip.begin() + 16, [](uint8_t v) { return v == 0xA5; }));
              EXPECT_TRUE(std::all_of(strip.end() - 16, strip.end(), [](uint8_t v) { return v == 0xA5; }));
            }
          }
        }
      }
    }
  }
}

TEST_F(SyntheticBoldTest, HalfSizeBoldUsesOneOutputPixelAndMatchingAdvance) {
  const Style style = static_cast<Style>(B | EpdFontFamily::SUP);
  EXPECT_EQ(renderer.getTextAdvanceX(1, "AB", style), 6);
  EXPECT_EQ(renderer.getTextWidth(1, "AB", style), 6);
  renderer.setOrientation(GfxRenderer::LandscapeCounterClockwise);
  renderer.clearScreen();
  renderer.drawText(1, 10, 10, "AB", true, style);
  for (int x = 9; x <= 16; ++x) {
    EXPECT_EQ(!pixel(panel, renderer.getOrientation(), x, 13), x >= 10 && x < 16);
  }
}

TEST_F(SyntheticBoldTest, SmallCapsAndRotatedSuperscriptExpandAfterScaling) {
  const auto caps = static_cast<Style>(B | EpdFontFamily::SMALL_CAPS);
  renderer.setOrientation(GfxRenderer::LandscapeCounterClockwise);
  renderer.clearScreen();
  renderer.drawText(1, 10, 10, "ab", true, caps);
  EXPECT_EQ(renderer.getTextAdvanceX(1, "ab", caps), 8);
  for (int x = 9; x < 19; ++x) {
    EXPECT_EQ(!pixel(panel, renderer.getOrientation(), x, 13), x >= 10 && x < 18);
  }

  renderer.clearScreen();
  const auto half = static_cast<Style>(B | EpdFontFamily::SUP);
  renderer.drawTextRotated90CW(1, 10, 40, "A█", true, half);
  for (int y = 32; y <= 41; ++y) {
    EXPECT_EQ(!pixel(panel, renderer.getOrientation(), 13, y), y >= 35 && y <= 40);
  }
}

TEST_F(SyntheticBoldTest, LogicalClipCanLeaveJustTheBoldColumnOnAnAbsolutePlane) {
  EpdFontData gray = data(true);
  EpdFont font(&gray);
  renderer.insertFont(5, EpdFontFamily(6, &font));
  renderer.setOrientation(GfxRenderer::Portrait);
  ASSERT_TRUE(renderer.displayGrayscaleBase(HalDisplay::GrayscaleMode::Absolute));
  renderer.setRenderMode(GfxRenderer::GRAYSCALE_MSB);
  renderer.clearScreen();
  renderer.setClipRect(13, 12, 1, 1);
  renderer.drawText(5, 10, 10, "A", true, B);
  for (int y = 11; y <= 14; ++y)
    for (int x = 9; x <= 14; ++x) EXPECT_EQ(!pixel(panel, renderer.getOrientation(), x, y), x == 13 && y == 12);
}

TEST_F(SyntheticBoldTest, SdPhysicalStyleAndCachedAdvancesMatchTheRasterForEveryMask) {
  for (uint8_t mask = 1; mask < 16; ++mask) {
    storage_test::files["font"] = cpfont(mask);
    SdCardFont sd;
    ASSERT_TRUE(sd.load("font"));
    const int id = 100 + mask;
    EpdFontFamily family(6, sd.getEpdFont(0), sd.getEpdFont(1), sd.getEpdFont(2), sd.getEpdFont(3));
    renderer.registerSdCardFont(id, &sd);
    renderer.insertFont(id, family);
    for (uint8_t style = 0; style < 4; ++style) {
      const auto request = static_cast<Style>(style);
      EXPECT_EQ(family.getData(request), sd.getEpdFont(sd.resolveStyle(style))->data);
      sd.buildAdvanceTable("AB ", static_cast<uint8_t>(1u << style));
      const int advance = family.needsSyntheticBold(request) ? 10 : 8;
      EXPECT_EQ(renderer.getTextAdvanceX(id, "AB", request), advance) << mask << ":" << style;
      EXPECT_EQ(renderer.getSpaceWidth(id, request), family.needsSyntheticBold(request) ? 3 : 2);
      EXPECT_EQ(renderer.getSpaceAdvance(id, 'A', 'B', request), renderer.getSpaceWidth(id, request));
    }
    renderer.removeFont(id);
  }
}

TEST_F(SyntheticBoldTest, RegularOnlyBuiltInKoreanUsesSameDecompressedBitmapForBold) {
  EpdFont body(&kimchi_batang_14_regular);
  renderer.insertFont(6, EpdFontFamily(14, &body));
  FontDecompressor decompressor;
  FontCacheManager cache(renderer.getFontMap(), renderer.getSdCardFonts(), renderer.getTtfFonts());
  cache.setFontDecompressor(&decompressor);
  renderer.setFontCacheManager(&cache);
  EXPECT_EQ(renderer.getTextAdvanceX(6, "한글", B), renderer.getTextAdvanceX(6, "한글", R) + 2);
  EXPECT_EQ(renderer.getTextAdvanceX(6, "한글", BI), renderer.getTextAdvanceX(6, "한글", B));
  for (int cycle = 0; cycle < 3; ++cycle) {
    cache.releaseSdFontCaches();
    renderer.clearScreen();
    renderer.drawText(6, 10, 10, "한글", true, B);
    EXPECT_TRUE(std::any_of(panel.pixels.begin(), panel.pixels.begin() + panel.getBufferSize(),
                            [](uint8_t p) { return p != 0xFF; }));
  }
  renderer.setFontCacheManager(nullptr);
}

TEST_F(SyntheticBoldTest, PrewarmScopeReusesKoreanBitmapsAcrossStylesAndScopes) {
  EpdFont body(&kimchi_batang_14_regular);
  renderer.insertFont(6, EpdFontFamily(14, &body));
  FontDecompressor decompressor;
  FontCacheManager cache(renderer.getFontMap(), renderer.getSdCardFonts(), renderer.getTtfFonts());
  cache.setFontDecompressor(&decompressor);
  renderer.setFontCacheManager(&cache);
  {
    auto scope = cache.createPrewarmScope();
    renderer.drawText(6, 10, 10, "한글 본문", true, R);
    renderer.drawText(6, 10, 50, "한글", true, B);
    scope.endScanAndPrewarm();
    EXPECT_GT(decompressor.getStats().pageBufferBytes, 0u);
  }
  EpdGlyph scratch;
  uint32_t index;
  const auto* glyph = body.getGlyph(0xD55C, scratch, &index);
  ASSERT_NE(glyph, nullptr);
  const auto* bitmap = decompressor.getBitmap(body.data, glyph, index);
  ASSERT_NE(bitmap, nullptr);
  for (const char* text : {"한글 본문", "한글"}) {
    auto scope = cache.createPrewarmScope();
    renderer.drawText(6, 10, 10, text, true, BI);
    scope.endScanAndPrewarm();
    EXPECT_EQ(decompressor.getStats().pageBufferBytes, 0u);
    EXPECT_EQ(decompressor.getStats().pageGlyphsBytes, 0u);
    EXPECT_EQ(decompressor.getStats().peakTempBytes, 0u);
    EXPECT_EQ(decompressor.getBitmap(body.data, glyph, index), bitmap);
    for (auto mode : {GfxRenderer::BW, GfxRenderer::GRAYSCALE_LSB, GfxRenderer::GRAYSCALE_MSB}) {
      renderer.setRenderMode(mode);
      renderer.clearScreen(mode == GfxRenderer::BW ? 0xFF : 0);
      renderer.drawText(6, 10, 10, text, true, BI);
    }
    EXPECT_EQ(decompressor.getStats().cacheMisses, 0u);
  }
  cache.clearCache();
  decompressor.resetStats();
  EXPECT_EQ(decompressor.prewarmCache(body.data, "한글"), 0);
  EXPECT_GT(decompressor.getStats().pageBufferBytes, 0u);
  renderer.setFontCacheManager(nullptr);
}

TEST_F(SyntheticBoldTest, RetainedBitmapsAreReleasedForFontRemovalAndFramebufferLoan) {
  EpdFont body(&kimchi_batang_14_regular);
  renderer.insertFont(6, EpdFontFamily(14, &body));
  FontDecompressor decompressor;
  FontCacheManager cache(renderer.getFontMap(), renderer.getSdCardFonts(), renderer.getTtfFonts());
  cache.setFontDecompressor(&decompressor);
  renderer.setFontCacheManager(&cache);
  auto prewarm = [&] {
    auto scope = cache.createPrewarmScope();
    renderer.drawText(6, 10, 10, "한글", true, R);
    scope.endScanAndPrewarm();
  };
  prewarm();
  {
    GfxRenderer::FrameBufferLoan loan(renderer);
    EXPECT_FALSE(renderer.hasFrameBuffer());
  }
  EXPECT_TRUE(renderer.hasFrameBuffer());
  prewarm();
  EXPECT_GT(decompressor.getStats().pageBufferBytes, 0u);
  renderer.removeFont(6);
  renderer.insertFont(6, EpdFontFamily(14, &body));
  prewarm();
  EXPECT_GT(decompressor.getStats().pageBufferBytes, 0u);
  renderer.setFontCacheManager(nullptr);
}
