# Beta checks on the site branch files

Branch files: 54 in `site/data/branches` (draft-1)  ·  bank sha256 d4502b69ce04ad65…

- **R-03** files: 54 of 54; questions per file: {100: 54}
- **R-01** questions with a valid T6 label: 5400 of 5400
- **R-16** branches whose IDs are exactly the bank's Q001–Q100: 54 of 54
- **R-06** largest single-letter share per branch: max 25%, min 25% (bank as supplied: correct answer first for 100 of 100)
  - letter counts in `academia_early_africa`: {'A': 25, 'B': 25, 'C': 25, 'D': 25}
- **R-11** answer-letter mismatches across all branches: 0; option-text mismatches: 180
- **R-05** branch pairs: 1431 (1296 differ in persona or stage, 135 region-only). Stems differing — persona/stage pairs: min 49, max 52 (target ≥ 20); region-only pairs: min 1, max 3 (target exactly 10)
  - AI-rewritten stems present in the files: 5400 (draft-1 carries the Sponsor's original text only)
- **R-12** files that decode as strict UTF-8: 54 of 54; U+FFFD replacement characters inherited from the bank: 0 in 0 questions ()
- **R-13** Flesch-Kincaid grade, all branches carry the same text in draft-1 (target: mean ≤ 10.0, none above 12.0):
  - PRIMARY, stem and each option scored as its own sentence: mean 10.0, median 10.6, min 4.5, max 11.9; above grade 10: 64 of 100; above grade 12: 0 of 100
  - sensitivity, stem and options scored as one passage: mean 10.3, median 10.7, min 5.0, max 12.0; above grade 10: 69 of 100; above grade 12: 0 of 100
- **R-07** (desired outcome) dimension counts per branch: {'cultures': 10, 'disciplines': 18, 'mindsets': 41, 'practices': 10, 'systems': 11, 'technologies': 10}
- file size per branch: 112,418–113,590 bytes; total 6,098,871 bytes
