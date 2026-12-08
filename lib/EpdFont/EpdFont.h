#pragma once
#include "EpdFontData.h"

class EpdFont {
  void getTextBounds(const char* string, int startX, int startY, int* minX, int* minY, int* maxX, int* maxY,
                     const EpdFont* fallback, bool syntheticBold, bool halfSize, bool fallbackBold,
                     bool omitMissing) const;

 public:
  const EpdFontData* data;
  explicit EpdFont(const EpdFontData* data) : data(data) {}
  ~EpdFont() = default;
  void getTextDimensions(const char* string, int* w, int* h, const EpdFont* fallback = nullptr,
                         bool syntheticBold = false, bool halfSize = false, bool fallbackBold = false,
                         bool omitMissing = true) const;

  // Emboldening is one output pixel, including at SUP/SUB scale. Zero-advance
  // marks stay overlays; all advancing glyphs use the same spacing contract.
  static constexpr int32_t advanceForRender(int32_t advance, bool syntheticBold, bool halfSize = false) {
    if (halfSize) advance = (advance + 1) / 2;
    return syntheticBold && advance > 0 ? advance + fp4::fromPixel(1) : advance;
  }

  static uint16_t solidAdvance(int ascender, uint16_t emAdvance);

  // Compact built-ins expand into scratch. SD and TTF retain their cache pointer identity.
  const EpdGlyph* getGlyph(uint32_t cp, EpdGlyph& scratch, uint32_t* index = nullptr) const;

  // Picks the face for cp. When neither font covers cp, omits it if omitMissing is true,
  // otherwise routes to the face that can draw the replacement glyph.
  const EpdFont* fontForCodepoint(uint32_t cp, const EpdFont* fallback, bool omitMissing = true) const;

  /// Like getGlyph(), but supplies metrics for missing solid block symbols.
  /// Synthetic solids return GlyphBitmapSource::SOLID through index.
  const EpdGlyph* getGlyphMetrics(uint32_t cp, EpdGlyph& scratch, uint32_t* index = nullptr) const;

  /// Returns true if this font covers `cp`: either via its in-RAM interval
  /// table or, for SD card fonts, via the coverageHandler that consults the
  /// full RAM-resident coverage index. Unlike getGlyph(), it never performs
  /// storage I/O and never falls back to the replacement glyph — it reports
  /// only what this font can render. Used by the UI script fallback to
  /// decide whether a string needs to be routed to another font.
  bool hasCodepoint(uint32_t cp) const;

  /// Returns the kerning adjustment (4.4 fixed-point in pixels) between two codepoints.
  /// Returns 0 if no kerning data exists for the pair.
  int8_t getKerning(uint32_t leftCp, uint32_t rightCp) const;

  /// Returns the ligature codepoint for a pair, or 0 if no ligature exists.
  uint32_t getLigature(uint32_t leftCp, uint32_t rightCp) const;

  /// Greedily applies ligature substitutions starting from cp, consuming
  /// as many following codepoints from text as possible. Returns the
  /// (possibly substituted) codepoint; advances text past consumed chars.
  uint32_t applyLigatures(uint32_t cp, const char*& text) const;
};
