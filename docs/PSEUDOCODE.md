# ISSIP capstone (EDSGN 460W, Penn State, Fall 2026) — alpha prototype.
# Generated with Claude (Anthropic; Claude Sonnet 5 via Claude Code workflow subagents, from a spec written by Claude Fable 5.1) on 2026-09-30 at the
# direction of Guilherme Franca (Treasurer). See AI-USE.md for the attribution record and
# the course GenAI-policy note. Human review and SME sign-off are required before any
# output of this software is delivered to ISSIP (SOW R-08, R-09, R-10).

# Pseudocode — `personalize`

Module-by-module pseudocode derived from `SPEC-personalize.md`. Written so a student can
re-implement the system from this document alone, without reading the generated code. See
`docs/BLOCK-DIAGRAM.md` for the system-level picture; this file is the function-level detail.

Conventions used throughout: `sha256hex(x)` = lowercase hex digest; `|` in a format string is a
literal separator byte, not boolean-or; all file writes are UTF-8 unless noted.

---

## 1. `bank.py` — parse and normalize the sponsor CSV

```
DIMENSIONS = (Disciplines, Systems, Cultures, Technologies, Practices, Mindsets)

function parse_q_type(q_type) -> (dimension, subtopic):
    # q_type looks like "T6_<Dimension>_<Subtopic>"; subtopic may itself contain "_"
    strip leading "T6_"
    split once more on "_" into (dim_raw, subtopic_rest)
    if dim_raw == "Culture":              # singular form seen 3x in the supplied bank
        dim_raw = "Cultures"
    if dim_raw not in DIMENSIONS:
        raise BankError(f"unknown dimension {dim_raw!r} in q_type {q_type!r}")
    return dim_raw, subtopic_rest (or "" if nothing followed)

function load_bank(path) -> Bank:
    read raw bytes from path
    bank_sha = sha256hex(raw bytes)
    decode text as utf-8-sig (strips a BOM if present)
    split into row records the way the sponsor's parser does: iterate lines, build up a
        "current block" of key:value pairs, and treat a wholly blank line as the
        end-of-block marker; the last block is kept even with no trailing blank line
    questions = []
    for each block, in file order, 1-based block_index:
        if block has no "Q_Question" or it is empty: raise BankError("missing stem", block_index)
        if block has no "Choice_Correct" or it is empty: raise BankError("missing correct", block_index)
        dimension, subtopic = parse_q_type(block["Q_Type"])
        distractors = tuple of each non-empty Choice_Distractor_1..4, in order (accept 1..5)
        links = regex-find all `https?://[^\s)\]]+` in Q_Hint
        providers = for each link: parse netloc, strip a leading "www.", lowercase
        qid = f"Q{001-based running index, zero-padded to 3}"
        qhash = sha256hex(stem + "\x1f" + correct + "\x1f" + "\x1e".join(distractors))[:16]
        build Question(qid, qhash, q_type, dimension, subtopic, creator, stem, correct,
                        distractors, hint, links, providers)
        append to questions
    if len(questions) == 0: raise BankError("bank has 0 questions")
    return Bank(questions=tuple(questions), sha=bank_sha, source_path=path)
```

---

## 2. `labels.py` — competency map (R-01) and classification (R-02)

```
HEURISTIC_ADAPTABLE_PATTERNS = [ ... one compiled regex per branch in SPEC section 4 ... ]
HEURISTIC_FIXED_PREFIXES = ("Which of the following", "What is", "Define",
                             "According to", "The term", "Which statement")

function heuristic_adaptable(stem) -> (label, confidence, note):
    head = stem[:120]
    if any scenario-opener pattern matches head, OR stem contains one of the
       " wants to | is experiencing | has been | during (a|the) | you are (a|the|an) |
       as (a|the) (manager|facilitator|lead|analyst|...)" substrings (case-insensitive):
        return ("adaptable", 0.5..0.8 scaled by which pattern matched, "")
    if stem startswith any HEURISTIC_FIXED_PREFIXES, OR stem reads as a list/definition ask:
        return ("fixed", 0.5..0.8, "")
    return ("fixed", 0.5, "needs_review")

function label_bank(bank, provider="heuristic", want_difficulty=False, run_id=None) -> LabelSet:
    rows = []
    for q in bank.questions:
        if provider == "heuristic":
            adaptable, conf, note = heuristic_adaptable(q.stem)
            difficulty, diff_source = "", ""     # heuristic never invents a difficulty proxy
            adaptable_source = "heuristic"
        else:   # "mock" or "anthropic"
            p = get_provider(provider)
            result, meta = p.generate_json(system=..., user=q as context, schema=LABEL_SCHEMA,
                                            task="label", run_id=run_id)
            adaptable, conf = result["adaptable"], result["confidence"]
            note = result.get("rationale", "")
            adaptable_source = provider
            if want_difficulty:
                dresult, dmeta = p.generate_json(..., schema=DIFFICULTY_SCHEMA,
                                                  task="difficulty", run_id=run_id)
                difficulty, diff_source = dresult["difficulty"], provider
            else:
                difficulty, diff_source = "", ""
        rows.append(row with qid, qhash, dimension, subtopic, adaptable, conf,
                     adaptable_source, difficulty, diff_source,
                     human_override_adaptable="", human_override_difficulty="", notes=note)
    return LabelSet(rows, labels_sha=sha256hex(serialized CSV bytes))

function effective_adaptable(row):
    return row.human_override_adaptable if non-empty else row.adaptable

function effective_difficulty(row):
    return row.human_override_difficulty if non-empty else row.difficulty

function summary_stats(labels) -> dict:
    return counts per dimension, count where effective_adaptable == "adaptable",
           count where difficulty is empty ("unlabeled")
```

---

## 3. `survey.py` — placement

```
function place(answers: dict) -> Placement:
    s1, s2, s3 = answers["s1"], answers["s2"], answers["s3"]
    if s2 == "other":
        return Placement(persona=None, region=s3, ..., needs_human=True,
                          reason="target_sector is other")
    if s2 != "same":
        persona = s2
    elif s1 != "other":
        persona = s1
    else:
        return Placement(persona=None, region=s3, ..., needs_human=True,
                          reason="current_sector is other and target_sector is same")
    region = s3
    return Placement(persona, region, career_stage=answers["s4"],
                      preferred_format=answers["s5"],
                      strong=answers["s6"], weak=answers["s7"],
                      needs_human=False, reason="")

function placement_key(placement) -> str:
    return f"{placement.persona}/{placement.region}"
```

Note the explicit `other` handling: `s2 == "other"` must short-circuit to `needs_human=True`
*before* falling back to `s1`, so an honest "I don't know my target sector" answer is never
silently mapped onto "industry".

---

## 4. `techniques.py` — deterministic techniques

```
function seed_rng(bank_sha, labels_sha, persona, region, seed) -> random.Random:
    key = f"{bank_sha}|{labels_sha}|{persona}|{region}|{seed}"
    seed_int = int(sha256hex(key)[:16], 16)
    return random.Random(seed_int)        # never touch the `random` module's global state

function balanced_positions(n, rng) -> list[letter]:
    # exactly floor(n/4) of each of A,B,C,D, remainder spread one-per-letter
    base = n // 4
    remainder = n - 4*base
    bag = [letter for letter in "ABCD" for _ in range(base)]
    for i in range(remainder):
        bag.append("ABCD"[i])             # spread the remainder, one letter at a time
    rng.shuffle(bag)
    return bag                            # bag[i] = correct-answer letter for item i

function apply_shuffle(items, rng) -> items':
    order = list(range(len(items))); rng.shuffle(order)
    items = [items[i] for i in order]                     # new question order
    positions = balanced_positions(len(items), rng)
    for item, letter in zip(items, positions):
        others = list(item.distractors); rng.shuffle(others)
        place item.correct at `letter`'s slot among A-D, others filling the rest in
            the shuffled order; record item.correct_letter = letter
    return items

function apply_dimension_blocks(items, persona, rng, params) -> items':
    order = params.dimension_order.get(persona, DIMENSIONS)   # placeholder table, team sets
    blocks = group items by dimension, preserving params order; within each block,
             rng.shuffle(block_items) (seeded, so still deterministic)
    return concat(blocks in order)

function apply_difficulty_ramp(items, labels, direction, rng) -> items':
    rated = [i for i in items if effective_difficulty(labels[i.qid]) != ""]
    if len(rated) == 0:
        record technique result: {skipped: "no difficulty labels"}
        return items unchanged
    unrated = [i for i in items if i not in rated]
    rng.shuffle(unrated)        # unrated items go last, in seeded order
    sort rated by effective_difficulty, ascending if direction == "easy_first" else descending
    return rated + unrated

function apply_resource_match(items, persona, region, preferred_format, catalog) -> items':
    for item in items:
        candidates = rows in catalog where row.qid == item.qid and row.persona == persona
                     and (row.region == region or row.region == "")
                     and (preferred_format is None or row.format == preferred_format)
        if candidates: pick the first (catalog is the authority on tie-break order)
                       item.resource_url, item.resource_provider = candidate.url, candidate.provider
        else: item.resource_url, item.resource_provider = item.hint's first link, its provider (or "", "")
    return items   # caller tallies provider shares for R-04 reporting

function apply(bank, labels, placement, config, variants, rng) -> OrderedSet:
    items = build initial SetItem list from bank questions (100 of them for the full bank),
            each carrying source="original", variant_axis=None
    items = join_variants(items, variants, placement)   # replace/extend with approved variants
                                                          # per SPEC section 6's fixed order
    items = apply_resource_match(items, placement.persona, placement.region,
                                  placement.preferred_format, config.catalog)
    if "difficulty_ramp" in config.techniques:
        items = apply_difficulty_ramp(items, labels, config.ramp_direction, rng)
    elif "dimension_blocks" in config.techniques:
        items = apply_dimension_blocks(items, placement.persona, rng, config.params)
    if "shuffle" in config.techniques:
        items = apply_shuffle(items, rng)
    assign item.position = 1-based index in final order
    return OrderedSet(items)
```

---

## 5. `llm.py` — provider interface and the Anthropic call shape

```
interface Provider:
    name: str
    function generate_json(system, user, schema, task, run_id, max_tokens=4096)
        -> (dict, CallMeta)

class MockProvider:
    function generate_json(system, user, schema, task, run_id, max_tokens):
        if task in ("label", "difficulty"):
            return (heuristic result for the embedded question, meta with model_served="mock")
        if task in ("e2e", "regional"):   # scenario_reset / regional_variant
            variant = { stem: f"[{persona} context] " + original.stem,
                        correct: original.correct, distractors: original.distractors,
                        hint: original.hint, change_note: "mock",
                        competency_unchanged: true, correct_answer_unchanged: true }
            return (variant, meta with model_served="mock")

class AnthropicProvider(model="claude-fable-5-1", effort="medium", fallbacks=True):
    function generate_json(system, user, schema, task, run_id, max_tokens):
        import anthropic            # lazy import; stdlib core never depends on it
        client = anthropic.Anthropic(api_key=os.environ["ISSIP_ANTHROPIC_API_KEY"])
            # raises KeyError -> wrap as ProviderError naming the env var, if absent
        kwargs = { model, max_tokens,
                   system: [{type:"text", text:system, cache_control:{type:"ephemeral"}}],
                   messages: [{role:"user", content:user}],
                   output_config: {effort, format:{type:"json_schema", schema}} }
            # Fable 5.1: never send `thinking`, never `tool_choice`, never a prefill turn
        try:
            if fallbacks:
                resp = client.beta.messages.create(betas=["server-side-fallback-2026-06-01"],
                                                    fallbacks=[{model:"claude-opus-4-8"}], **kwargs)
            else:
                resp = client.messages.create(**kwargs)
        except anthropic.BadRequestError as e:
            if "fallbacks" in str(e) or "betas" in str(e):
                resp = client.messages.create(**kwargs)     # retry once, fallbacks dropped
                flag "fallbacks_unsupported" on the resulting CallMeta
            else: raise
        except anthropic.NotFoundError: raise ProviderError("bad model id")
        except anthropic.RateLimitError: let SDK retries run; if still raised, re-raise
        except (anthropic.APIStatusError, anthropic.APIConnectionError): raise

        spend_log.log_call(resp, task=task, run_id=run_id)   # ALWAYS, even on a refusal;
            # on ImportError of spend_log: append a JSON line to
            # personalize/out/spend-fallback.jsonl and warn — never crash the run for this

        if resp.stop_reason == "refusal":
            category = resp.stop_details.category if present else None
            return ({}, CallMeta(..., refused=True, refusal_category=category))
        text = first "text" content block of resp
        try: data = json.loads(text)
        except JSONDecodeError: raise ProviderError("schema-constrained output was not JSON")
        return (data, CallMeta(provider="anthropic", model_requested=model,
                                model_served=resp.model, response_id=resp.id,
                                stop_reason=resp.stop_reason,
                                input_tokens=resp.usage.input_tokens,
                                output_tokens=resp.usage.output_tokens,
                                cache_read_tokens=..., cache_write_tokens=...,
                                refused=False, refusal_category=None,
                                prompt_sha256=sha256hex(system + "\n" + user), ts=now_iso()))
        # F14 (policy, MINOR, 2026-09-30 fix round): corrected from "\x1e" -- llm.py's actual
        # AnthropicProvider.generate_json uses a literal newline separator:
        #   prompt_sha = hashlib.sha256((system + "\n" + user).encode("utf-8")).hexdigest()
        # ("\x1e"/"\x1f" above in the qhash formula is unrelated and correct -- matches
        # bank.py's compute_qhash exactly.)

    function generate_batch(requests: list[(custom_id, system, user, schema)], task):
        build a list of Request(custom_id=..., params=MessageCreateParamsNonStreaming(**kwargs
            for that request)) — never pass `fallbacks` here, Batches rejects them
        batch = client.messages.batches.create(requests=requests_list)
        loop: sleep(30s); status = client.messages.batches.retrieve(batch.id).processing_status
              print progress; break when status == "ended"; give up past 24h elapsed
        results = {}
        for r in client.messages.batches.results(batch.id):
            results[r.custom_id] = parse like the single-call path above
        spend_log.log_batch(client, batch.id, task=task)      # once, after the loop ends
        return results
```

---

## 6. `variants.py` — generation + caching + review join

```
function generate_variants(bank, labels, provider, axis, keys, run_id, batch=False,
                            only_missing=True):
    targets = []
    if axis == "persona":
        for q in bank.questions where effective_adaptable(labels[q.qid]) == "adaptable":
            for persona in keys: targets.append((q, "persona", persona))
    else:   # axis == "region"
        for q in bank.questions where q.dimension == "Cultures":
            for region in keys: targets.append((q, "region", region))

    if only_missing:
        targets = [t for t in targets if cache file variants/<axis>/<key>/<qid>.json
                                         does not already exist]

    render system/user prompts per target from prompts/system_v1.txt +
        prompts/scenario_reset_v1.txt (axis=="persona") or regional_variant_v1.txt (axis=="region")
    save the rendered user prompt to variants/<axis>/<key>/<qid>.prompt.txt (gitignored)
    # F14 (policy, MINOR, 2026-09-30 fix round): corrected path shape -- variants.py's
    # variant_path()/_save_variant() actually write to variants/<axis>/<key>/<qid>.prompt.txt,
    # not variants/prompts/<qid>-<axis>-<key>.txt

    if batch:
        requests = [(f"{q.qid}:{axis}:{key}", system, user, VARIANT_SCHEMA) for each target]
        results = provider.generate_batch(requests, task=axis-specific c1 slug)
    else:
        results = { (q.qid,axis,key): provider.generate_json(system, user, VARIANT_SCHEMA,
                                                               task=slug, run_id=run_id)
                    for each target }

    for (qid, axis, key), (data, meta) in results.items():
        if data is {} (refused):
            write variant file with refused=True, no stem/correct/distractors
        else:
            ok = data.get("competency_unchanged", True) and data.get("correct_answer_unchanged", True)
            review_status = "unreviewed" if ok else "revise"      # R-11: flagged, not blocked
            write variants/<axis>/<key>/<qid>.json with data + review_status + provenance_id
        append one record to provenance/log.jsonl (section 7 below) — content text is NOT
            duplicated into that log; only the file path pointer is

function load_variants(dir) -> dict[(qid,axis,key) -> Variant]:
    walk dir, parse each JSON file, key by the (qid,axis,key) its path encodes

function join_review_status(variants, review_log):
    outcomes = read_log(review_log)                 # dict[(qid,axis,key)] -> latest outcome
    for v in variants: v.review_status = outcomes.get((v.qid,v.axis,v.key), "unreviewed")
    return variants
```

---

## 7. `provenance.py` — R-10 log and competency map

```
function record(qid, qhash, axis, key, tool, model_requested, model_served, response_id,
                 prompt_template, prompt_version, prompt_sha256, system_sha256,
                 rendered_prompt_path, input_tokens, output_tokens, cache_read_tokens,
                 stop_reason, refused, flags) -> provenance_id:
    provenance_id = str(uuid.uuid4())      # module-level RNG, independent of the seeded RNG
    append one JSON line to provenance/log.jsonl with all the fields above plus ts=now_iso(),
        reviewer=null, review_outcome=null, review_date=null
    return provenance_id

function write_competency_map(labels, path):
    write CSV with columns qid,qhash,dimension,subtopic,adaptable — one row per label row,
        using effective_adaptable(row)

function summary(log_path) -> dict:
    read all records; return counts grouped by model_served, by axis, and count(refused=True)
```

---

## 8. `review.py` — R-08 batches, R-09 log, KPI

```
function make_batches(bank, labels, variants) -> list[Batch]:
    batches = []
    for q in bank.questions:
        vs = [v for v in variants if v.qid == q.qid]
        if vs is empty: continue
        rng = seed_rng(bank.sha, labels.sha, q.qid, "", 0)   # batch-local seed, deterministic
        labelled = assign letters A, B, C... to vs in an rng-shuffled order
        write review/batches/<qid>.md: original question first, then each labelled variant
        write review/batches/<qid>.key.json: {label -> (axis, key)} mapping
        append rows to review/rating-sheet.csv: one row per (qid, variant_label) with columns
            batch_id, qid, variant_label, q1_relevance_1_3 (blank), q2_hint_usefulness_1_3 (blank),
            q3_more_relevant (blank), q4_comment (blank), reviewer (blank), date (blank)
        batches.append(Batch(qid, original=q, variants=vs, mapping=labelled))
    if review/log.csv absent: write its header row (section 9's column list)
    return batches

function read_log(path) -> dict[(qid,axis,key) -> outcome]:
    result = {}
    for row in csv rows in file order:
        result[(row.qid, row.axis, row.key)] = row.outcome   # later rows overwrite earlier ones
    return result

function kpi(labels, variants, log):
    adaptable_qids = {q.qid for q where effective_adaptable(labels[q.qid]) == "adaptable"}
    scenario_covered = count of qid in adaptable_qids where, for ALL three personas,
        log.get((qid, "persona", persona)) == "approved"
    scenario_coverage = scenario_covered / len(adaptable_qids)   # 0.0 if adaptable_qids is empty

    cultures_qids = {q.qid for q where q.dimension == "Cultures"}
    regional_covered = count of qid in cultures_qids where count of regions with
        log.get((qid,"region",region)) == "approved" == 6
    regional_coverage = regional_covered / max(len(cultures_qids), 1)

    departures = count of variants where competency_unchanged == False
                 or correct_answer_unchanged == False
    total_batches = number of qids with at least one variant
    batches_pending = total_batches - count of qids where every variant for that qid
                       has a non-"unreviewed" outcome in log
    return KPI(scenario_coverage, regional_coverage, departures, batches_pending) + a
        markdown table rendering the above — report 0.0 / batches_pending=total_batches
        honestly when log is empty, never suppress a zero
```

---

## 9. `export.py` — CSV + HTML + manifest

```
function write_csv(ordered_set, path):
    open path for writing, encoding="utf-8-sig", newline=""       # BOM + \r\n for Excel (R-19)
    writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    write header row (the 19 columns from SPEC section 11)
    for item in ordered_set: write one row, option_a..option_d derived from
        item.options sorted by letter, correct_option = item.correct_letter

function data_key_for(qid, correct_text, content_salt) -> str:
    return sha256hex(f"{content_salt}|{qid}|{correct_text}")

function write_html(ordered_set, path, meta):
    content_salt = meta.content_sha[:12]
    render a standalone HTML page, structure modelled on the sponsor's quiz_output.html:
        header: title, persona, region, build date (from meta, not datetime.now()),
                 technique list, "review status: {approved} approved / {unreviewed} unreviewed"
        if meta.counts.unreviewed > 0 and include_unreviewed: show banner
            "DRAFT — contains AI-rewritten questions not yet SME-reviewed"
        if meta.counts.mock > 0 and allow_mock: show banner "MOCK"
        for each item, in position order:
            show position, dimension chip, stem, hint (italic), 4 radio options in
                A-D display order — NEVER set `value="correct"` or any attribute that
                reveals which option is correct
            embed data-key = data_key_for(item.qid, item.correct_text, content_salt)
                              as a data-* attribute on the question block
        embed a small <script>: on Submit, for each question, hash the selected option's
            text with crypto.subtle.digest("SHA-256", ...) and compare hex to data-key;
            tally and display only the total score (never which items were wrong)
        if crypto.subtle is unavailable: render "Scoring needs a modern browser" instead
            of the scoring script
    write path/answer-key.csv next to it: columns qid, position, correct_option — the
        separated answer key (never embedded in the HTML or its attributes)

function build_manifest(ordered_set, bank, labels, persona, region, techniques, seed,
                         provider, model) -> dict:
    content_sha = sha256hex(the exact bytes written to questions.csv)
    counts = { total: len(ordered_set),
               variants_used: count where item.source == "llm",
               unreviewed: count where item.review_status == "unreviewed",
               mock: count where item.source == "mock" }
    return { built_at: now_iso(), persona, region, bank_sha: bank.sha,
             labels_sha: labels.sha, techniques, seed, provider, model, counts,
             content_sha, files: [paths written for this set] }
```

---

## 10. `readability.py` — Flesch-Kincaid grade

```
function syllable_count(word) -> int:
    word = word.lower()
    groups = regex-find all "[aeiouy]+" in word          # count vowel groups as syllables
    n = len(groups)
    if word ends with "e" and not word ends with "le" and n > 1: n -= 1   # drop silent e
    return max(n, 1)

function fk_grade(text) -> float:
    sentences = max(1, count of regex-splits on "[.!?]+" that leave non-empty text)
    words = regex-find all "\b[\w'-]+\b" in text
    if len(words) == 0: return 0.0
    syllables = sum(syllable_count(w) for w in words)
    grade = 0.39*(len(words)/sentences) + 11.8*(syllables/len(words)) - 15.59
    return grade                           # raw value returned; callers clamp at 0 for display
```

---

## 11. `checks.py` — the determinism seed and the review-gate rule, restated as rules

```
# The determinism seed (R-20), restated here because two different modules depend on it
# reaching the exact same value independently (techniques.py for ordering, checks.py for
# the rebuild-equality test):
seed_int(bank_sha, labels_sha, persona, region, seed) =
    int(sha256hex(f"{bank_sha}|{labels_sha}|{persona}|{region}|{seed}")[:16], 16)
# Same five inputs -> same seed_int -> same random.Random -> byte-identical CSV/HTML/manifest.
# Different seed, or different labels_sha (e.g. a human override changed one row), -> different
# seed_int -> a *different* deterministic output, which is the R-20 "different seed" test case.

# The review-gate rule (restated from spec section 0), the one branch every caller of
# export/build must implement identically:
function gate(variant) -> allowed:
    if variant.source == "mock":
        return allow_mock flag is set            # else excluded entirely, never silently kept
    if variant.review_status == "approved":
        return True
    return include_unreviewed flag is set         # if True, item is kept AND a banner is shown

# R-20 check itself: build the same (bank, labels, persona, region, seed) twice in memory
# (two independent calls into export.build_manifest / write_csv, no process restart needed)
# and assert the two content_sha values are byte-equal.
```
