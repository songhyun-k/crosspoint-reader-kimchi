# Korean font source provenance

These inputs are copied without modification from the user-provided
`crosspoint-reader-ko` Git object `84a39194dfce1ebd772ac9163df0a59daa0d72dc`.
The source files are tracked; `convert-korean-fonts.py` verifies their SHA256
before conversion and never writes the inputs. The tracked snapshot
`korean-font-sources.json` preserves copyright, author, family/style, version
and embedded licensing metadata. Fonts retain their own terms, separate from the MIT license for the original
CrossPoint code and the GPLv3 license for the combined firmware.

## Pretendard

Original font: Pretendard Regular, Version 1.309. Copyright 2023 Kil Hyung-jin;
the project's OFL notice also retains its original 2021 copyright. SIL Open
Font License 1.1, Reserved Font Name Pretendard. The upstream license is retained
in `Pretendard/OFL.txt`. The reduced bitmap font's primary name is **Kimchi UI**;
“Pretendard” identifies its source, not an endorsement. The source credits for
Inter, Noto Sans CJK/Source Han Sans and M PLUS 1p remain in the source name table
and the generated provenance JSON.

The bitmap includes exactly the agreed KS X 1001 2,350 Hangul syllables,
alongside the existing converter's non-Hangul coverage and the source's Jamo.

Primary license: https://github.com/orioncactus/pretendard/blob/v1.3.9/LICENSE

## KoPub Batang

The selected file is **KoPub Batang Light, Version 2.1.1; Build Release**,
copyright **2018 Korea Publisher Society; designed by FONTRIX Inc.** Its name
table has no license text or URL. The pinned KO repository has no KoPub license
file. The converter retains all 11,172 precomposed Hangul syllables, the source's
4,620 Hanja and the agreed Jamo/punctuation intervals. No Bold source is present.

The converted family is named **KoPubBatang**; catalogue descriptions identify
KoPub Batang Light as its source.
