#include "EpdFontFamily.h"

const EpdFont* EpdFontFamily::getFont(const Style style) const {
  if (useFallbackOnly()) return fallbackFont(style);
  // Extract font style bits; render-time overlay bits do not affect font selection.
  const bool hasBold = (style & BOLD) != 0;
  const bool hasItalic = (style & ITALIC) != 0;

  if (hasBold && hasItalic) {
    if (boldItalic) return boldItalic;
    if (bold) return bold;
    if (italic) return italic;
  } else if (hasBold && bold) {
    return bold;
  } else if (hasItalic && italic) {
    return italic;
  }

  // Sparse SD families must agree with SdCardFont's advance-table fallback.
  if (!regular) {
    if ((hasBold || hasItalic) && boldItalic) return boldItalic;
    if (bold) return bold;
    return italic ? italic : boldItalic;
  }
  return regular;
}

bool EpdFontFamily::needsSyntheticBold(const Style style, const EpdFontData* glyphData) const {
  if (!(style & BOLD)) return false;
  const auto* resolved = getFont(style);
  if (!resolved) return false;
  if (glyphFallback && (useFallbackOnly() || (glyphData && glyphData != resolved->data))) {
    return glyphFallback->needsSyntheticBold(style);
  }
  const bool isBoldFace = resolved == bold || resolved == boldItalic;
  const bool aliasesNormal = (regular && resolved->data == regular->data) || (italic && resolved->data == italic->data);
  return !isBoldFace || aliasesNormal;
}

void EpdFontFamily::getTextDimensions(const char* string, int* w, int* h, const Style style) const {
  const auto* font = getFont(style);
  const auto* fallback = fallbackFont(style);
  const bool halfSize = (style & (SUP | SUB)) != 0;
  const bool fallbackBold = glyphFallback && glyphFallback->needsSyntheticBold(style);
  font->getTextDimensions(string, w, h, fallback, needsSyntheticBold(style), halfSize, fallbackBold);
  if (font != fallback && useFallbackOnly()) {
    fallback->getTextDimensions(string, w, h, fallback, fallbackBold, halfSize);
  }
}

const EpdFontData* EpdFontFamily::getData(const Style style) const { return getFont(style)->data; }

const EpdGlyph* EpdFontFamily::getGlyph(const uint32_t cp, const Style style, const EpdFontData** glyphData) const {
  const auto* font = glyphFont(cp, style);
  if (!font) return nullptr;
  const auto* glyph = font->getGlyph(cp);
  if (useFallbackOnly() && font != fallbackFont(style)) {
    font = glyphFont(cp, style);
    glyph = font ? font->getGlyph(cp) : nullptr;
  }
  if (glyphData && font) *glyphData = font->data;
  return glyph;
}

bool EpdFontFamily::hasCodepoint(const uint32_t cp, const Style style) const {
  return getFont(style)->hasCodepoint(cp) || (glyphFallback && fallbackFont(style)->hasCodepoint(cp));
}

int8_t EpdFontFamily::getKerning(const uint32_t leftCp, const uint32_t rightCp, const Style style) const {
  const auto* font = glyphFont(leftCp, style);
  return font && font == glyphFont(rightCp, style) ? font->getKerning(leftCp, rightCp) : 0;
}

uint32_t EpdFontFamily::applyLigatures(const uint32_t cp, const char*& text, const Style style) const {
  const auto* font = getFont(style);
  return !glyphFallback || font->hasCodepoint(cp) ? font->applyLigatures(cp, text) : cp;
}

bool EpdFontFamily::useFallbackOnly() const {
#if CROSSPOINT_VECTOR_FONTS
  return glyphFallback && glyphLoadFailed && glyphLoadFailed->load(std::memory_order_relaxed);
#else
  return false;
#endif
}

const EpdFont* EpdFontFamily::fallbackFont(const Style style) const {
  return glyphFallback ? glyphFallback->getFont(style) : nullptr;
}

const EpdFont* EpdFontFamily::glyphFont(const uint32_t cp, const Style style) const {
  return getFont(style)->fontForCodepoint(cp, fallbackFont(style));
}

const EpdGlyph* EpdFontFamily::getGlyphMetrics(const uint32_t cp, EpdGlyph& solidFallback, const Style style,
                                               const EpdFontData** glyphData) const {
  const auto* font = glyphFont(cp, style);
  if (!font) return nullptr;
  const auto* glyph = font->getGlyphMetrics(cp, solidFallback);
  if (useFallbackOnly() && font != fallbackFont(style)) {
    font = glyphFont(cp, style);
    glyph = font ? font->getGlyphMetrics(cp, solidFallback) : nullptr;
  }
  if (glyphData && font) *glyphData = font->data;
  return glyph;
}
