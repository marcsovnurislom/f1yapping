# Fonts

All five families are licensed under the SIL Open Font License 1.1 (free to self-host and ship).
Files are the variable "wght" builds, Cyrillic + Latin subsets, taken from Fontsource.

| Family | Use | Source |
|---|---|---|
| Unbounded | display: logo, positions, section titles | https://github.com/googlefonts/unbounded |
| Onest | interface, headlines | https://github.com/simpals/onest |
| Source Serif 4 | article body | https://github.com/adobe-fonts/source-serif |
| JetBrains Mono | all numbers | https://github.com/JetBrains/JetBrainsMono |
| Fira Sans Extra Condensed (`fsec-*`, CSS name "Fira XC") | front page headlines, logo | https://github.com/bBoxType/FiraSans |

All files are slimmed by `scripts/subset_fonts.py` (unused glyphs, features and hinting removed;
copyright and name records kept). Source Serif 4 keeps only the 400–700 part of its weight axis,
the range the site uses; its `@font-face` rules say the same.
