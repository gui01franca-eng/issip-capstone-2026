# Beta checks on the site branch files

Branch files: 54 in `site/data/branches (draft-2, review fixes of 2026-11-13)`  ·  bank sha256 eb08b66c980411e4…

- **R-03** files: 54 of 54; questions per file: {100: 54}
- **R-01** questions with a valid T6 label: 5400 of 5400
- **R-16** branches whose IDs are exactly the bank's Q001–Q100: 54 of 54
- **R-06** largest single-letter share per branch: max 25%, min 25% (bank as supplied: correct answer first for 100 of 100)
  - letter counts in `academia_early_africa`: {'A': 25, 'B': 25, 'C': 25, 'D': 25}
- **R-11** answer-letter mismatches across all branches: 0; option-text mismatches: 180
- **R-05** branch pairs: 1431 (1296 differ in persona or stage, 135 region-only). Stems differing — persona/stage pairs: min 99, max 100 (target ≥ 20); region-only pairs: min 1, max 3 (target, as the Sponsor accepted it on 2026-10-08: "region-only pairs differ exactly in the cultures questions that have regional variants")
  - region-only pairs that differ, per cultures question (of 135 region-only pairs; a question differs if its stem, options, answer, explanation or resource_url differ): Q030 0, Q031 0, Q032 135, Q033 0, Q034 0, Q035 0, Q036 0, Q037 45, Q038 81, Q039 0
  - differing cultures questions with no regional version (neither sibling's source contains 'region'), counted per region-only pair and question: 0 of 261 (target 0)
  - region-only pairs that differ in a question outside the cultures set: 0 of 135 (target 0)
  - AI-rewritten stems present in the files: 5400 (draft-2 carries rewritten text; questions per branch with source != 'original': min 100, max 100 of 100; by source: plain-rewrite 18, variant-leadin 2655, variant-region+leadin 81, variant-sector-stage 2646)
- **R-12** files that decode as strict UTF-8: 54 of 54; U+FFFD replacement characters inherited from the bank: 0 in 0 questions ()
- **R-13** Flesch-Kincaid grade of every question in all 54 branches (5400 question instances); the branches carry different text in draft-2 (V2.2 target: no question above grade 12.0, mean reported):
  - PRIMARY, stem and each option scored as its own sentence: mean 9.87, median 10.21, min 5.06, max 11.99; above grade 10: 3077 of 5400; above grade 12: 0 of 5400 (0 distinct question IDs); highest 11.99 (academia_late_africa, Q011)
  - per branch (table at the end): branch means 9.55–10.18, lowest min 5.06, highest max 11.99; branches with a question above grade 12: 0 of 54
  - sensitivity, stem and options scored as one passage: mean 10.06, median 10.30, min 5.11, max 13.42; above grade 10: 3239 of 5400; above grade 12: 54 of 5400
- **R-07** (desired outcome) dimension counts per branch: {'cultures': 10, 'disciplines': 18, 'mindsets': 41, 'practices': 10, 'systems': 11, 'technologies': 10}
- file size per branch: 119,300–120,945 bytes; total 6,494,700 bytes

## Per branch: rewritten questions (source != 'original') and R-13 grade (PRIMARY scoring: the stem and each option as its own sentence)

| branch | questions | rewritten | mean | min | max | above 12.0 |
|---|---:|---:|---:|---:|---:|---:|
| academia_early_africa | 100 | 100 | 10.17 | 6.51 | 11.84 | 0 |
| academia_early_east-asia | 100 | 100 | 10.17 | 6.51 | 11.84 | 0 |
| academia_early_middle-east | 100 | 100 | 10.18 | 6.51 | 11.84 | 0 |
| academia_early_south-america | 100 | 100 | 10.17 | 6.51 | 11.84 | 0 |
| academia_early_south-asia | 100 | 100 | 10.17 | 6.51 | 11.84 | 0 |
| academia_early_western | 100 | 100 | 10.17 | 6.51 | 11.84 | 0 |
| academia_late_africa | 100 | 100 | 9.75 | 5.06 | 11.99 | 0 |
| academia_late_east-asia | 100 | 100 | 9.74 | 5.06 | 11.99 | 0 |
| academia_late_middle-east | 100 | 100 | 9.75 | 5.06 | 11.99 | 0 |
| academia_late_south-america | 100 | 100 | 9.74 | 5.06 | 11.99 | 0 |
| academia_late_south-asia | 100 | 100 | 9.75 | 5.06 | 11.99 | 0 |
| academia_late_western | 100 | 100 | 9.75 | 5.06 | 11.99 | 0 |
| academia_mid_africa | 100 | 100 | 9.98 | 6.01 | 11.96 | 0 |
| academia_mid_east-asia | 100 | 100 | 9.98 | 6.01 | 11.96 | 0 |
| academia_mid_middle-east | 100 | 100 | 9.98 | 6.01 | 11.96 | 0 |
| academia_mid_south-america | 100 | 100 | 9.97 | 6.01 | 11.96 | 0 |
| academia_mid_south-asia | 100 | 100 | 9.98 | 6.01 | 11.96 | 0 |
| academia_mid_western | 100 | 100 | 9.98 | 6.01 | 11.96 | 0 |
| government_early_africa | 100 | 100 | 9.88 | 6.31 | 11.97 | 0 |
| government_early_east-asia | 100 | 100 | 9.88 | 6.31 | 11.97 | 0 |
| government_early_middle-east | 100 | 100 | 9.88 | 6.31 | 11.97 | 0 |
| government_early_south-america | 100 | 100 | 9.88 | 6.31 | 11.97 | 0 |
| government_early_south-asia | 100 | 100 | 9.88 | 6.31 | 11.97 | 0 |
| government_early_western | 100 | 100 | 9.88 | 6.31 | 11.97 | 0 |
| government_late_africa | 100 | 100 | 9.90 | 6.21 | 11.66 | 0 |
| government_late_east-asia | 100 | 100 | 9.89 | 6.21 | 11.66 | 0 |
| government_late_middle-east | 100 | 100 | 9.90 | 6.21 | 11.66 | 0 |
| government_late_south-america | 100 | 100 | 9.89 | 6.21 | 11.66 | 0 |
| government_late_south-asia | 100 | 100 | 9.89 | 6.21 | 11.66 | 0 |
| government_late_western | 100 | 100 | 9.90 | 6.21 | 11.66 | 0 |
| government_mid_africa | 100 | 100 | 9.56 | 5.44 | 11.78 | 0 |
| government_mid_east-asia | 100 | 100 | 9.56 | 5.44 | 11.78 | 0 |
| government_mid_middle-east | 100 | 100 | 9.56 | 5.44 | 11.78 | 0 |
| government_mid_south-america | 100 | 100 | 9.55 | 5.44 | 11.78 | 0 |
| government_mid_south-asia | 100 | 100 | 9.56 | 5.44 | 11.78 | 0 |
| government_mid_western | 100 | 100 | 9.56 | 5.44 | 11.78 | 0 |
| industry_early_africa | 100 | 100 | 9.92 | 6.66 | 11.67 | 0 |
| industry_early_east-asia | 100 | 100 | 9.91 | 6.66 | 11.67 | 0 |
| industry_early_middle-east | 100 | 100 | 9.92 | 6.66 | 11.67 | 0 |
| industry_early_south-america | 100 | 100 | 9.91 | 6.66 | 11.67 | 0 |
| industry_early_south-asia | 100 | 100 | 9.91 | 6.66 | 11.67 | 0 |
| industry_early_western | 100 | 100 | 9.91 | 6.66 | 11.67 | 0 |
| industry_late_africa | 100 | 100 | 9.95 | 6.55 | 11.95 | 0 |
| industry_late_east-asia | 100 | 100 | 9.94 | 6.55 | 11.95 | 0 |
| industry_late_middle-east | 100 | 100 | 9.95 | 6.55 | 11.95 | 0 |
| industry_late_south-america | 100 | 100 | 9.94 | 6.55 | 11.95 | 0 |
| industry_late_south-asia | 100 | 100 | 9.94 | 6.55 | 11.95 | 0 |
| industry_late_western | 100 | 100 | 9.95 | 6.55 | 11.95 | 0 |
| industry_mid_africa | 100 | 100 | 9.70 | 6.06 | 11.73 | 0 |
| industry_mid_east-asia | 100 | 100 | 9.70 | 6.06 | 11.73 | 0 |
| industry_mid_middle-east | 100 | 100 | 9.70 | 6.06 | 11.73 | 0 |
| industry_mid_south-america | 100 | 100 | 9.70 | 6.06 | 11.73 | 0 |
| industry_mid_south-asia | 100 | 100 | 9.70 | 6.06 | 11.73 | 0 |
| industry_mid_western | 100 | 100 | 9.70 | 6.06 | 11.73 | 0 |
