# R-03: the 54 question sets as CSV and HTML (draft-2.1)

These files hold ISSIP's confidential question text and answer key. They stay on the private sponsor-content branch and must never be merged into master, and must not be posted or attached anywhere outside the team and ISSIP.
- csv/ and html/ hold one file per set, named by branch id (54 sets: 3 sectors x 3 career stages x 6 regions, 100 questions each, 5400 questions).
- CSV is UTF-8 with a byte order mark, one row per question, in the order the JSON file lists them (the site shows the questions in a fresh random order for every attempt); the "hint" column is the JSON "explanation" and "hint_links" is its "resource_url".
- HTML is self-contained with no external requests; links appear as text and the correct option is in bold.
- Generated on 2026-11-20 from beta/site/data/branches/*.json at sponsor-content ce98f7f (version draft-2.1) with make_r03_files.py; Q023 is keyed A in all 54 sets.
- Regenerate with: python -I beta/draft1/sets/make_r03_files.py beta/site/data/branches beta/draft1/sets
- Check run: a verifier compared every CSV and HTML file with its JSON (row or block counts, question ids, key letters, stems, Q023, no external references) and passed; the 108 files were also regenerated; the 54 CSV files are byte-identical to the 2026-11-18 build, and each of the 54 HTML files differs from that build in one line only, the confidentiality line in its header box.
