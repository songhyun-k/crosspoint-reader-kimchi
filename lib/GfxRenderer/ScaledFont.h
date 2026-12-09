#pragma once

#include <EpdFont.h>

class GfxRenderer;

// The Plus uses one scaled copy of the built-in Kimchi UI face. Reserve its
// metrics and bitmap space together at startup; rasterize only glyphs we draw.
class ScaledFont {
 public:
  ScaledFont() = default;
  ScaledFont(const ScaledFont&) = delete;
  ScaledFont& operator=(const ScaledFont&) = delete;
  ~ScaledFont();
  bool init(const GfxRenderer& renderer, const EpdFontData& source, float scale);
  const EpdFont* font() const { return &font_; }

 private:
  static const uint8_t* bitmapFor(void* ctx, const EpdGlyph* glyph);
  static int8_t kerningFor(void* ctx, uint32_t leftCp, uint32_t rightCp);
  const uint8_t* scaleGlyph(uint32_t index);

  const GfxRenderer* renderer_ = nullptr;
  const EpdFontData* source_ = nullptr;
  int scale256_ = 256;
  uint32_t glyphCount_ = 0;
  EpdGlyph* glyphs_ = nullptr;
  uint8_t* bitmaps_ = nullptr;
  EpdFontData data_{};
  EpdFont font_{&data_};
};
