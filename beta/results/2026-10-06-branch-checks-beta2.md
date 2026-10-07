# Beta checks on the site branch files, beta-2 build
Beta-2 build: answer key re-derived from the bank and exporter version after the evening audit; 78 of 100 letters differ from the tested beta-1 build; all checks hold.

Branch files: 54 in `C:\Users\gui01\Capstone Project Fall 2026 (ISSIP)\09 Repo\beta\site\data\branches`  ·  bank sha256 eb08b66c980411e4…

- **R-03** files: 54 of 54; questions per file: {100: 54}
- **R-01** questions with a valid T6 label: 5400 of 5400
- **R-16** branches whose IDs are exactly the bank's Q001–Q100: 54 of 54
- **R-06** largest single-letter share per branch: max 25%, min 25% (bank as supplied: correct answer first for 100 of 100)
  - letter counts in `academia_early_africa`: {'A': 25, 'B': 25, 'C': 25, 'D': 25}
- **R-11** answer-letter mismatches across all branches: 0; option-text mismatches: 0
- **R-05** branch pairs: 1431 (1296 differ in persona or stage, 135 region-only). Stems differing — persona/stage pairs: min 0, max 0 (target ≥ 20); region-only pairs: min 0, max 0 (target exactly 10)
  - AI-rewritten stems present in the files: 0 (beta-1 carries the Sponsor's original text only)
- **R-12** files that decode as strict UTF-8: 54 of 54; U+FFFD replacement characters inherited from the bank: 0 in 0 questions ()
- **R-13** Flesch-Kincaid grade, all branches carry the same text in beta-1 (target: mean ≤ 10.0, none above 12.0):
  - PRIMARY, stem and each option scored as its own sentence: mean 14.8, median 14.6, min 7.2, max 24.4; above grade 10: 92 of 100; above grade 12: 80 of 100
  - sensitivity, stem and options scored as one passage: mean 16.1, median 15.6, min 9.5, max 31.5; above grade 10: 97 of 100; above grade 12: 91 of 100
- **R-07** (desired outcome) dimension counts per branch: {'cultures': 10, 'disciplines': 18, 'mindsets': 41, 'practices': 10, 'systems': 11, 'technologies': 10}
- **R-20** generator → exporter rebuilt from scratch: 54 of 54 files byte-identical
- file size per branch: 114,997–115,019 bytes; total 6,210,378 bytes

Notes (saved 2026-10-06 23:36 ET):
- How it was run: the beta-2 files were rebuilt independently from scratch into a scratch folder with the README's path B (`--version beta-2`) and passed to the script as the third argument; the R-20 line compares that rebuild with the files in `beta\site\data\branches` (the deployed build).
- Beta-1 (the tested build, `beta\gen2\branches`) against beta-2, over all 54 files and 5,400 question entries: stems, option texts and the text of the correct answer are identical; the correct answer's letter differs in 78 of 100 questions (the same 78 in every file). Each build has one answer key (25/25/25/25), and the deployed key equals the rebuild's (`key_sha` dfd12834e8ea...).
- The script's R-13 line still prints the V2.0 target (mean ≤ 10.0, none above 12.0) and the label "beta-1"; the grades above are those of these beta-2 files (the same text), and the team's target is now grade 12 (VCRM V2.1).
- The browser tests (R-20, R-22) were run on beta-1 and were not repeated on beta-2.
