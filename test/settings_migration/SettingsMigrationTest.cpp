#include <ObfuscationUtils.h>

#include <cassert>
#include <cstdlib>
#include <cstring>

#include "SettingsList.h"
#include "util/PluginLocations.h"

namespace {
JsonDocument disk;
int writes = 0;

// Reboot from a fully normalized document. It must not request another SD write.
void reloadClean() {
  disk.clear();
  SETTINGS.toJson(disk);
  writes = 0;
  assert(SETTINGS.loadFromFile());
  assert(writes == 0);
}
}  // namespace

bool PersistableStoreBase::readDocFromFile(const char*, JsonDocument& doc) { return doc.set(disk); }
bool PersistableStoreBase::writeDocToFile(const char*, const JsonDocument& doc) {
  ++writes;
  return disk.set(doc);
}

bool PluginLocations::anyPluginInstalledOnDisk() { return false; }
String obfuscation::obfuscateToBase64(const std::string&) { std::abort(); }
std::string obfuscation::deobfuscateFromBase64(const char*, size_t, bool*, bool*) { std::abort(); }

int main() {
  assert(SETTINGS.fontFamily == 3 && SETTINGS.fontPointSize == 14 && SETTINGS.keyboardLayouts == 1);
  assert(SETTINGS.language == static_cast<uint8_t>(Language::KO));
  assert(SETTINGS.paragraphIndentSpaces == 2);
  reloadClean();

  auto entries = getSettingsList(nullptr);
  const bool hasShortcut = !disk["shortcutButtonTapAction"].isNull();
  assert(hasShortcut == static_cast<bool>(FREEINK_DEVICE_METALIO_EINK4_PLUS));
#if FREEINK_DEVICE_METALIO_EINK4_PLUS
  disk["shortcutButtonTapAction"] = static_cast<uint8_t>(HomeButtonAction::Bookmark);
  assert(SETTINGS.loadFromFile());
  reloadClean();
  assert(disk["shortcutButtonTapAction"] == static_cast<uint8_t>(HomeButtonAction::Bookmark));
#endif
  assert(std::none_of(entries.begin(), entries.end(),
                      [](const auto& s) { return s.key && std::strcmp(s.key, "paragraphIndent") == 0; }));
  auto it =
      std::find_if(entries.begin(), entries.end(), [](const auto& s) { return s.nameId == StrId::STR_FONT_FAMILY; });
  assert(it != entries.end() && it->valueGetter && it->valueSetter);
  assert((it->enumValues == std::vector<StrId>{StrId::STR_NOTO_SANS, StrId::STR_KIMCHI_BATANG}));
  for (int index : {0, 1}) {
    it->valueSetter(index);
    reloadClean();
    assert(it->valueGetter() == index);
    assert(disk["fontFamily"].as<int>() == (index == 0 ? 1 : 3));
  }

  const std::string readerName(80, 'R'), uiName(81, 'U');
  SdCardFontRegistry registry;
  registry.families.push_back({readerName, {10, 14}});
  auto family = buildFontFamilySetting(&registry);
  assert(family.enumStringValues.size() == 3 && family.enumStringValues[2] == readerName);
  disk["uiFontFamilyName"] = uiName;
  disk["language"] = "EN";
  disk["characterWrap"] = 0;
  assert(SETTINGS.loadFromFile());
  family.valueSetter(2);
  reloadClean();
  assert(family.valueGetter() == 2 && disk["sdFontFamilyName"] == readerName && disk["uiFontFamilyName"] == uiName);
  assert(SETTINGS.language == static_cast<uint8_t>(Language::EN) && disk["language"] == "EN");
  assert(SETTINGS.characterWrap == 0 && disk["characterWrap"] == 0);
  family.valueSetter(0);
  reloadClean();
  assert(disk["sdFontFamilyName"].isNull() && disk["uiFontFamilyName"] == uiName);

  for (int id : {0, 2}) {
    for (bool explicitSd : {false, true}) {
      disk.clear();
      disk["fontFamily"] = id;
      if (explicitSd) disk["sdFontFamilyName"] = "MyFont";
      assert(SETTINGS.loadFromFile());
      const char* expected = explicitSd ? "MyFont" : id == 0 ? "NotoSerif" : "OpenDyslexic";
      assert(SETTINGS.fontFamily == 1 && std::strcmp(SETTINGS.sdFontFamilyName, expected) == 0);
      reloadClean();
      assert(disk["fontFamily"] == 1 && disk["sdFontFamilyName"] == expected);
    }
  }

  for (int spacing : {0, 1}) {
    for (int mode : {0, 1}) {
      for (bool widthPresent : {false, true}) {
        disk.clear();
        disk["extraParagraphSpacing"] = spacing;
        disk["paragraphIndent"] = mode;
        if (widthPresent) disk["paragraphIndentSpaces"] = 5;
        assert(SETTINGS.loadFromFile());
        reloadClean();
        assert(disk["paragraphIndent"].isNull());
        assert(SETTINGS.paragraphIndentSpaces == (widthPresent ? 5 : spacing ? 0 : 2));
      }
    }
    disk.clear();
    disk["extraParagraphSpacing"] = spacing;
    assert(SETTINGS.loadFromFile());
    reloadClean();
    assert(disk["paragraphIndent"].isNull());
    assert(SETTINGS.paragraphIndentSpaces == (spacing ? 0 : 2));
  }

  disk.clear();
  disk["extraParagraphSpacing"] = false;
  assert(SETTINGS.loadFromFile());
  reloadClean();
  assert(SETTINGS.extraParagraphSpacing == 0 && SETTINGS.paragraphIndentSpaces == 2);

  for (int width : {-1, 0, 2, 5, 300}) {
    disk.clear();
    disk["paragraphIndentSpaces"] = width;
    assert(SETTINGS.loadFromFile());
    reloadClean();
    assert(disk["paragraphIndent"].isNull());
    assert(SETTINGS.paragraphIndentSpaces == std::clamp(width, 0, 5));
  }

  disk.clear();
  disk["keyboardLayouts"] = 0;
  disk["lineSpacing"] = 3;
  disk["hyphenationEnabled"] = 1;
  disk["longPressMenuFunction"] = CrossPointSettings::LP_MENU_BOOKMARK;
  disk["shortPwrBtn"] = CrossPointSettings::PWR_CONFIRM;
  disk["blePageTurnerEnabled"] = 1;
  assert(SETTINGS.loadFromFile());
  reloadClean();
  assert(disk["paragraphIndent"].isNull() &&
         SETTINGS.paragraphIndentSpaces == (SETTINGS.extraParagraphSpacing ? 0 : 2));
  assert(disk["keyboardLayouts"] == 0 &&
         disk["lineHeight"] == static_cast<uint8_t>(CrossPointSettings::LINE_SPACING_145));
  assert(disk["hyphenationEnabled"] == 0 && disk["blePageTurnerEnabled"] == 1);
  assert(disk["homeButtonLongPressAction"] == static_cast<uint8_t>(HomeButtonAction::Bookmark));
  assert(disk["shortPwrBtn"] == static_cast<uint8_t>(CrossPointSettings::PWR_CONFIRM));
}
