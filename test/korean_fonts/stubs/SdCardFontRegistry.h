#pragma once
#include <cstdint>
#include <string>
#include <vector>

// Storage discovery is not part of the point-size policy under test.
struct SdCardFontFamilyInfo {
  std::string name;
  std::vector<uint8_t> points;
  bool vector = false;
  std::vector<uint8_t> availableSizes() const { return points; }
};
class SdCardFontRegistry {
 public:
  static constexpr size_t FAMILY_NAME_CAPACITY = 128;
  std::vector<SdCardFontFamilyInfo> families;
  int getFamilyCount() const { return static_cast<int>(families.size()); }
  const std::vector<SdCardFontFamilyInfo>& getFamilies() const { return families; }
  const SdCardFontFamilyInfo* findFamily(const std::string& name) const {
    for (const auto& family : families) {
      if (family.name == name) return &family;
    }
    return nullptr;
  }
};
