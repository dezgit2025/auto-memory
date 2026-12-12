# Claude Code provider: opt-in full-text mode (`feat/cc-full-text`)

Design and interface for the builder. The tests under
`src/session_recall/providers/claude_code/tests/test_full_text_*.py` (plus `_full_text_helpers.py` and
`fixtures_full_text/`) are the contract: make them pass **without editing them**. Written test-first on 2026-12-12
from main `17b0ed0`.

## Why

The Claude Code index keeps cut-down copies of each session (user messages cut at 500 characters, the assistant's
first record only, question dialogs dropped, logs read to 5,000 lines). An owner who wants a searchable record of
what was decided needs the whole text. Full-text mode is **opt-in**, so other users of the package see no change.

## Rules for the builder

- **Stdlib only**, no new runtime dependency.
- **One function per file** for new code (2–3 tightly coupled functions at most, e.g. `coverage.py`).
  **Soft cap 200, hard cap 300 lines per file; functions < 40 lines.** `index.py` is at exactly 300 lines today: any
  line added there must be paid for by moving code out (e.g. `_upsert_session` / `_prune_old_sessions` into their own
  files). The refresh lives in a new file.
- **`pytest src/ -q` ends with 0 failures and 0 warnings.** Run it outside the Claude Code sandbox: the `codex_fix`
  tests need `sandbox-exec`, which cannot nest (inside the sandbox 12 of them fail with `sandbox_unavailable`). Use a
  venv on Homebrew Python 3.14 with `pip install -e ".[dev]"` (uv's standalone Python has a built-in `_sqlite3`
  that breaks one `codex_fix` test).
- **Never write `~/.copilot/session-store.db`.** Tests use `tmp_path`, `SESSION_RECALL_CC_INDEX_PATH` and a
  monkeypatched projects folder, never `~/.claude`, `~/.claude/.sr-index.db` or the owner's archive.
- **Data rules:** nothing in full-text mode or the refresh deletes a session, a turn or a log. `--rebuild` is
  untouched (and refused together with `--refresh`).
- **Tests are read-only for the builder**, including `_full_text_helpers.py`, the fixture logs and the goldens.
- Look up `detect.CC_PROJECTS_DIR`, `detect.list_session_files` and `reader._CLAUDE_PROJECTS_ROOT` **at call time**
  (as `build_index` does with its function-level import): the tests monkeypatch those module attributes. Read
  `SESSION_RECALL_CC_FULL_TEXT` at call time too, never at import.
- **Before committing:** search the changed files for anything that weakens a test or hides code from a check:
  pytest marks that disable a test or expect it to fail, plugins or loops that run a failed test again,
  coverage-exclusion comments, and type-checker or linter suppression comments, comments included. There must be
  none. `ruff check src/` clean.
- **Rule 13** (regression gate) applies: fill in the report at the end of this file.
- Commits: explicit paths only (`git commit -m "..." -o -- <paths>`), no AI attribution.

## The setting

`SESSION_RECALL_CC_FULL_TEXT=1` turns full-text mode on. Any other value (unset, `0`, empty, `true`, `yes`) is off.

## Mode off = today's output, byte for byte

With the setting off, `parse_session`, the index rows and the `list` / `search` / `files` / `show` CLI output are
exactly what `17b0ed0` produced. The goldens in `tests/fixtures_full_text/golden_off/` were captured once from the
unmodified code at `17b0ed0` (the capture script set the env as `setup_env(..., full=False)` does, parsed each
fixture log, ran `build_index()` and the five CLI commands in `CLI_GOLDEN_CASES`). **Never regenerate them from new
code**; if one stops matching, the change is the bug. Test: `test_full_text_mode_off.py`.

## Parsing in full-text mode (`reader.parse_session`, same signature)

Same session dict and the **same four keys per turn** (`user`, `assistant`, `assistant_summary`, `timestamp`); no
schema change, no extra keys. Session-level fields (`id`, `cwd`, `repository`, `branch`, `version`, `first_seen`,
`last_seen`, `files`, `files_count`, `summary`, `turns_count`) follow the old rules (`summary` = last-prompt, else
the first turn's user text cut at 120, then 200).

1. **Line cap:** no 5,000-line cap; the 1 MB per-line cap stays (oversize lines are ignored). `iter_jsonl_bounded`
   in `providers/common.py` is shared with the Copilot provider: its default must not change (add an optional
   argument or a new function).
2. **Turn boundaries:** a turn starts at a **real user prompt** (a `user` record whose content is not a tool result)
   or at a **question answer** (below). Every other `tool_result` record is ignored, as today.
3. **`user`:** a string content is kept whole. A list content is `" ".join(block["text"] for each text block)`, in
   order, nothing cut (the old joiner, so the coverage rule below can match old rows). Image and other blocks add
   nothing.
4. **`assistant`:** the text of every `text` block of every `assistant` record from the turn's start to the next
   boundary, joined with `"\n\n"`. `tool_use` and `thinking` blocks add nothing. A string content counts as one text.
5. **`assistant_summary`:** `assistant[:300]`.
6. **`timestamp`:** the first assistant record's timestamp in the turn (as today); a turn with no assistant record
   takes the timestamp of the user record that started it.
7. **Prompts with no reply are kept** (as a turn with `assistant` `""`), unlike the old reader, which dropped a prompt
   followed by another prompt or by the end of the log. This loses nothing old rows had, so coverage still holds.

## Question-answer turns

An `AskUserQuestion` `tool_use` block (in an assistant record) and the `tool_result` block with the same
`tool_use_id` become one turn, placed where the `tool_result` record is, with this exact `user` text (lines joined
by `"\n"`):

```
[question-answer]
Q: <question 1>
Options: <option label 1> | <option label 2> | ...
Q: <question 2>
Options: ...
Answer: <the tool_result content, verbatim>
```

- **Marker:** the first line is exactly `[question-answer]`, so `user_msg.startswith("[question-answer]\n")` finds
  these turns (BM4 selects them by it; index_check counts them by it). No other turn starts with it.
- Questions come from the tool_use's `input.questions`, in order; the `Options:` line lists each option's `label`
  and is left out when a question has no options. Headers, descriptions and `multiSelect` are not shown.
- `Answer:` is the tool_result `content` verbatim: a string as is; a list of blocks as its text blocks joined with
  `"\n"`. It holds the chosen labels and any notes the user typed. A rejected dialog (`is_error`) is still a
  question-answer turn; its answer is the rejection text.
- Its `assistant` is the assistant text after the answer up to the next boundary (rule 4); its `timestamp` follows
  rule 6. Test: `test_full_text_reader.py`.

## Coverage rule (shared with work-brain's `index_check`)

Used by the refresh to decide whether a session may be replaced, and implemented again (same rule, same cases) by
`build_memory.index_check` in the owner's work-brain repo (`scripts/build-memory/tests/INDEX-CHECK-API.md` points
here). Module: `providers/claude_code/coverage.py`.

**`msg_covers(old: str, new: str) -> bool`**: the new user text keeps every character of the old one. True when

- (a) `new.startswith(old)`; or
- (b) `len(old) <= 500` and `old` splits as `A + " " + B` where `len(A) >= 300`, `new.startswith(A)`, the last 300
  characters of `A` begin at the start of `old` or right after a space, and `new` has a space at some position
  `j >= len(A)` with `new[j + 1:].startswith(B)`.

Why (b): the old reader cut each text block at 300, joined the pieces with `" "` and cut the whole at 500. So an old
list prompt is the full text with one gap: the rest of one block longer than 300 is missing between a 300-character
piece and the separator. Two such gaps can't fit in 500 characters (300 + 1 + 300 > 500), so one gap is enough, and
every character of `old` is still present in `new`, in order: real loss is never accepted. A gap anywhere other
than after exactly 300 characters of a block is rejected. Rows longer than 500 come from full-text mode and must be a
plain prefix.

**`first_uncovered(old: list[str], new: list[str]) -> int | None`**: question-answer turns (and kept prompts with no
reply) shift `turn_index`, so turns are matched **in order**: walk the old turns; for each, move forward through the
new turns to the first one not yet used whose text covers it (`msg_covers`), and use it. Return the position (0-based,
in `old`) of the first old turn with no match, or `None` when every old turn is covered. Greedy earliest matching is
exact for this kind of in-order matching. A session passes only when `first_uncovered(...)` is `None`, which also
means it has at least as many turns as before. Test: `test_full_text_coverage.py`.

## Refresh: `session-recall-cc index --refresh`

New file `providers/claude_code/refresh.py`, **`refresh_index() -> dict`**; the CLI flag calls it (the index
schema error text says `cc-index`; the real subcommand is `index`). `--refresh` and `--rebuild` are mutually
exclusive: together they exit 2 and change nothing.

- Opens the index as `build_index` does (`SESSION_RECALL_CC_INDEX_PATH`), parses **every** `.jsonl` log still on
  disk (same symlink and root checks as `build_index`), **ignoring** `SESSION_RECALL_JSONL_DAYS` and the
  `last_run_epoch` cut-off, in the current mode (full-text if the setting is on).
- For each parsed session: not in the index → insert it. In the index → replace it (the existing upsert) **only if**
  `first_uncovered(old user_msgs in turn_index order, new turns' user texts)` is `None`; otherwise leave the session's
  rows exactly as they were and report it in `kept`.
- **Never deletes:** no prune at the end, whatever `SESSION_RECALL_CC_PRUNE_DAYS` says (unset means 90 days for a
  normal run); sessions whose log is gone stay untouched and are counted in `missing_logs`.
- Returns `{"refreshed": <sessions written>, "kept": [session ids left as they were], "missing_logs": <index
  sessions with no log on disk>, "errors": <logs that could not be read>}`. The CLI prints it as JSON and exits 0.
- Test: `test_full_text_refresh.py`.

## Index, file mode, output tiers

- **Index:** same tables and columns. In full-text mode the stored row equals the parsed turn (read-back test), and
  FTS covers the whole text (a word at character ~950 is found).
- **File mode 600:** after `build_index` or `refresh_index`, in either mode, the index file (and any `-wal` / `-shm`
  beside it) is mode 600, for a new file and for an existing 644 one. It now holds more personal text.
- **Output tiers** (the repo's progressive-disclosure rule): `ClaudeCodeProvider.search` returns `user_msg` cut at
  500 characters; `get_session(full=False)` returns each turn's `user_msg` and `assistant_msg` cut at 500
  (`assistant_summary` as stored). `get_session(full=True)` returns whole text; the CLI exposes it only as
  **`show --full`** (opt-in). `search` has no full-text flag. With the setting off every stored value is already
  ≤ 500, so output is unchanged. Test: `test_full_text_index.py`.

## Test map

| Requirement | Test file |
|---|---|
| Whole user messages, whole-turn replies, summary 300, question-answer turns, kept prompts, 6,000-line log, 1 MB cap, only `1` turns it on | `test_full_text_reader.py` |
| Mode off byte for byte (parse, index rows, CLI) and the 5,000-line cap when off | `test_full_text_mode_off.py` |
| Coverage rule and in-order matching | `test_full_text_coverage.py` |
| Refresh: cut-offs ignored, no prune (unset / 1), gone logs kept, never fewer turns or shorter text, mode-off index upgraded, CLI, refused with `--rebuild` | `test_full_text_refresh.py` |
| Read-back, search past 500, mode 600, output tiers, `show --full` | `test_full_text_index.py` |

At hand-over (17b0ed0 + tests): 64 of the 81 new tests fail (missing `coverage` / `refresh` modules, full-text
behaviour, mode 600, `--refresh`, `--full`); the other 17 are guards that pass before and after (11 mode-off goldens,
session fields, the 1 MB cap, four values other than `1`). The 575 existing tests pass. A throwaway reference
implementation (not committed) passed all 656, so the tests can all be met together.

## Rule-13 regression report

Run 2026-12-12 on branch `a765ac2` against main `17b0ed0` (both exported with `git archive`). Every run points
`SESSION_RECALL_CC_INDEX_PATH` at one **copy** of the pre-refresh snapshot (`sr-index-20261212.db.gz`, 153 sessions,
4,259 turns, mode 600); never the live index. `HOME` points at an empty folder and `SESSION_RECALL_CC_PRUNE_DAYS=99999`,
so the 60-second stale-index rebuild reads no real logs and prunes nothing. Machine load at start: 3.9 / 3.8 / 4.3
(`uptime`, 10 cores). Setting off on both sides unless a column says "mode on".

Command (A = main, B = branch; the console script maps to `cli:main`, which has no `__main__`, so each side is run as
`PYTHONPATH=<side>/src python -c "from session_recall.providers.claude_code.cli import main; main()" <args>`):
`search <q> --days 3650` (also `--limit 50`), `list --days 3650 --limit 50`, `files --days 3650 --limit 50`,
`show <id>` (a 162-turn and a 23-turn session).

### Correctness (`main` vs branch, setting off, `--days 3650`)

| Command | main results | branch results | Lost |
|---|---|---|---|
| search `memory` | 10 | 10 (mode on: 10) | none, stdout byte-identical |
| search `session recall` | 10 | 10 (10) | none, identical |
| search `session-recall` | 10 | 10 (10) | none, identical |
| search `CLAUDE.md` | 10 | 10 (10) | none, identical |
| search `src/main.py` | 0 | 0 (0) | none, identical |
| search `qzxjvwkpfoo` (zero hit) | 0 | 0 (0) | none, identical |
| search `plan --limit 50` | 50 | 50 (50) | none, identical |
| list | 50 | 50 (50) | none, identical |
| files | 50 | 50 (50) | none, identical |
| show 162-turn session | 162 turns | 162 (162) | none, identical |
| show 23-turn session | 23 turns | 23 (23) | none, identical |

Mode on (read commands over the same old-style index) is also byte-identical to main for all 11 commands.

### Latency (interleaved A/B, medians)

End to end, 15 interleaved rounds per command (order alternated each round, 1 warm-up each), whole CLI process:

| Command / query | main median | branch median | Δ | Budget |
|---|---|---|---|---|
| search memory | 47.4 ms | 46.7 ms | -0.8 ms (-1.7%) | pass |
| search session recall | 49.1 | 49.8 | +0.7 ms (+1.3%) | pass |
| search session-recall | 44.5 | 45.5 | +1.0 ms (+2.3%) | pass |
| search CLAUDE.md | 46.8 | 46.4 | -0.4 ms (-0.8%) | pass |
| search src/main.py | 45.3 | 47.0 | +1.7 ms (+3.8%) | pass |
| search zero-hit | 44.8 | 44.8 | +0.0 ms (+0.1%) | pass |
| search plan --limit 50 | 47.1 | 47.2 | +0.1 ms (+0.2%) | pass |
| list | 46.0 | 46.5 | +0.5 ms (+1.1%) | pass |
| files | 45.0 | 45.1 | +0.2 ms (+0.3%) | pass |
| show 162-turn | 44.1 | 45.0 | +1.0 ms (+2.2%) | pass |
| show 23-turn | 45.0 | 45.9 | +0.9 ms (+2.1%) | pass |

Budget: end-to-end median above +10% **and** +10 ms blocks; the largest delta is +3.8% / +1.7 ms. Ceiling 250 ms per
read command: all about 45-50 ms. Mode on (12 rounds, branch with `SESSION_RECALL_CC_FULL_TEXT=1`): every delta between
-1.3% and +1.9% (largest +0.8 ms).

In process (`ClaudeCodeProvider` call, 40 samples per query = 4 child processes x 10 calls, children alternated A, B, B-on):

| Query | main median | branch median | Δ | branch, mode on |
|---|---|---|---|---|
| search memory | 0.67 ms | 0.67 | -0.00 (-0.6%) | 0.68 (+1.5%) |
| search session recall | 1.16 | 1.14 | -0.02 (-1.7%) | 1.12 (-3.6%) |
| search session-recall | 0.97 | 1.03 | +0.06 (+5.7%) | 1.02 (+5.2%) |
| search CLAUDE.md | 1.79 | 1.82 | +0.03 (+1.5%) | 1.82 (+1.6%) |
| search zero-hit | 0.48 | 0.49 | +0.01 (+2.1%) | 0.45 (-6.5%) |
| search plan --limit 50 | 2.86 | 2.85 | -0.01 (-0.4%) | 2.86 (+0.0%) |
| list | 0.59 | 0.56 | -0.04 (-6.1%) | 0.62 (+5.4%) |
| files | 1.05 | 1.08 | +0.03 (+2.8%) | 1.06 (+1.5%) |
| show 162-turn | 0.60 | 0.66 | +0.05 (+8.5%) | 0.67 (+11.2%) |

Budget: in process above +25% **and** +2 ms is investigated; the largest delta is +0.06 ms. All differences are
sub-millisecond noise, so no A/A control run was needed (no result within 20% of a budget).

### Verdict

PASS. Setting off: no result lost on any command (stdout byte-identical to main), no latency regression (largest
end-to-end delta +1.7 ms / +3.8%, in process +0.06 ms). The read path changed only by cutting `search` and `show`
output at 500 characters, which is a no-op when every stored value is already at most 500. Full-text mode adds no
read-path cost on the same index. The write paths (`index`, `index --refresh`) add a `chmod` of the index files and,
in full-text mode, parse whole logs; they are not on the read-command budget. `pytest src/ -q`: 656 passed, 0 warnings.
