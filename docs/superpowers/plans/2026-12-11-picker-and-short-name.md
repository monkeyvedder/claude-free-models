# Short command name + click-to-pick selector Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rename the skill to `free` (`/free`) and let the user choose models with `AskUserQuestion` clicks: favorites + "Others".

**Architecture:** `free_models.py` gains a script-managed favorites store (`--fav`) and a `--picker` command that prints JSON; `SKILL.md` only maps that JSON onto `AskUserQuestion` (max 4 options per question). Favorites are families, never pinned IDs.

**Tech Stack:** Python 3.10+ stdlib, `unittest`, Claude Code skill/plugin manifests.

**Spec:** `docs/superpowers/specs/2026-12-11-picker-and-short-name-design.md`

## Global Constraints

- Python 3.10+, standard library only; tests offline: `python -m unittest discover -s tests -v`.
- Skill `name: free`; plugin name stays `freellm` (`/plugin install freellm@claude-free-models` keeps working).
- Version bumps `1.0.0` → `1.1.0` in `free_models.py` (`VERSION`), `plugin.json`, `marketplace.json`.
- Favorites: families not IDs; stored in `KEY_DIR / "favorites"` (honours `FREE_MODELS_KEY_DIR`), one per line; max 3; defaults `nemotron ultra`, `kimi`, `glm` when the file is missing.
- Claude never reads the favorites file or key folder directly; only via the CLI.
- Repo text (code, docs, CHANGELOG, SKILL.md) in English. No commits unless the owner asks (global rule); no `Co-Authored-By`/Claude attribution anywhere.

## Review Focus

- Favorites file with blanks, `#` comments, duplicates, mixed case → cleaned and deduped.
- Favorite family no longer in any catalogue → dropped from the picker, no crash.
- File exists but empty → zero favorites (not defaults); damaged/non-UTF-8 file → treated as missing (defaults).
- `--fav` list/remove work with no active provider; `--fav add` beyond 3 or for an unknown family → error, file unchanged.
- `--picker` output stays valid JSON with non-ASCII text.

---

### Task 1: Rename skill to `free`

**Files:**
- Move: `skills/free-models/` → `skills/free/` (`git mv`)
- Modify: `skills/free/SKILL.md` (frontmatter `name: free`, title, `/free-models` → `/free`), `tests/test_free_models.py:11` (path), `.github/workflows/tests.yml:27-28`, `README.md` (all `skills/free-models`, `/free-models`, `/freellm:free-models` mentions), `skills/free/scripts/free_models.py` (docstring only if it names the skill dir)

**Interfaces:** Produces: script path `skills/free/scripts/free_models.py` (later tasks use it).

- [ ] **Step 1: Run the baseline** — `python -m unittest discover -s tests -v`; Expected: all pass.
- [ ] **Step 2: Move and rename** — `git mv skills/free-models skills/free`; set `name: free` in SKILL.md; fix every path/command reference listed above (grep `free-models` and keep only the script filename `free_models.py`, the repo name, the key folder `~/.config/free-models/` and cache folder, which do not change).
- [ ] **Step 3: Verify** — `python -m unittest discover -s tests -v` passes; `python skills/free/scripts/free_models.py --version` prints the version; `grep -rn "skills/free-models" .` (excluding `.git` and `docs/`) returns nothing.

### Task 2: Favorites store and `--fav`

**Files:**
- Modify: `skills/free/scripts/free_models.py` (constants near line 80, functions after `ordered`, `main`)
- Test: `tests/test_free_models.py` (new `class Favorites(unittest.TestCase)`)

**Interfaces:**
- Produces: `DEFAULT_FAVORITES = ["nemotron ultra", "kimi", "glm"]`, `MAX_FAVORITES = 3`
- Produces: `favorites_file() -> Path` (`KEY_DIR / "favorites"`, evaluated at call time)
- Produces: `load_favorites() -> list[str]` — lowercase, stripped, `#` comments and blanks skipped, deduped keeping order, capped at `MAX_FAVORITES`; missing or undecodable file → `DEFAULT_FAVORITES`; empty file → `[]`
- Produces: `save_favorites(favs: list[str]) -> None` — atomic (same temp-file + `os.replace` approach as `_write_json`), one per line
- Produces: `change_favorite(action: str, family: str, cats: dict[str, list[str]]) -> list[str]` — `action` in `{"add","remove"}`; returns the new list and saves it; `sys.exit(msg)` on: unknown action, add when already `MAX_FAVORITES` (and family not present), add when `cats` is non-empty and `best(family, cats)` is `None`; add of an existing favorite is a no-op; remove of a missing one is a no-op
- CLI: `--fav [add|remove]` (`nargs="?"`, `const="list"`), family in the existing positional `model`; `list` prints one favorite per line; handled in `main()` **before** the "No active provider" exit, computing `provs` locally (list/remove never need a provider; add validates only when `active()` is non-empty)

- [ ] **Step 1: Write failing tests** in `Favorites` (each patches `fm.KEY_DIR` to a temp dir): `test_missing_file_gives_defaults`; `test_file_is_cleaned` (write `"# x\n\nKimi\nkimi\n glm \nGLM\n"` → `["kimi","glm"]`); `test_empty_file_means_no_favorites`; `test_undecodable_file_gives_defaults` (write bytes `b"\xff\xfe\x00"`); `test_add_and_remove_roundtrip`; `test_add_over_limit_exits_and_keeps_file` (assert `SystemExit`, file text unchanged); `test_add_unknown_family_exits` (`cats={"nvidia": NVIDIA}`, family `"nonexistent"`); `test_add_without_catalogue_skips_validation` (`cats={}`); `test_remove_works_without_providers` (`cats={}`).
- [ ] **Step 2: Run** `python -m unittest tests.test_free_models.Favorites -v`; Expected: FAIL (`AttributeError`).
- [ ] **Step 3: Implement** the interfaces above plus the `--fav` argument and its early branch in `main()`; update the module docstring usage block with `--fav` and `--picker`.
- [ ] **Step 4: Run** the full suite; Expected: all pass. Manual check: `python skills/free/scripts/free_models.py --fav` prints the three defaults (with `FREE_MODELS_KEY_DIR` pointing at an empty temp dir).

### Task 3: `--picker` JSON

**Files:**
- Modify: `skills/free/scripts/free_models.py` (new `VARIANTS`, `build_picker`, `main` branch, `VERSION = "1.1.0"`)
- Test: `tests/test_free_models.py` (new `class Picker(unittest.TestCase)`)

**Interfaces:**
- Consumes: `load_favorites()`, `best(query, cats)`, `KNOWN_FAMILIES`, `live_catalogs`
- Produces: `VARIANTS = {"nemotron": ["ultra", "lightning", "bolt", "vl"]}`
- Produces: `build_picker(cats: dict[str, list[str]]) -> dict` returning
  `{"favorites": [{"query","provider","model"}], "others": [{"family","query","provider","model","variants": [{"query","provider","model"}]}]}`
  - `favorites`: each stored favorite that `best()` resolves, in stored order; unresolved ones are dropped.
  - `others`: each family of `KNOWN_FAMILIES` with a resolvable model, **excluding families already shown as a favorite** (compare the first token of each favorite query: favorite `nemotron ultra` removes family `nemotron`); `query` is the family name; `variants` lists `VARIANTS[family]` entries whose `best(f"{family} {v}")` resolves to a model different from the family's own pick, else `[]`.
- CLI: `--picker` prints `json.dumps(build_picker(live_catalogs(provs, a.refresh, a.paid)), ensure_ascii=False)`; needs active providers like `--latest`.

- [ ] **Step 1: Write failing tests** in `Picker` with `cats = {"nvidia": NVIDIA, "openrouter": OPENROUTER}` and `fm.KEY_DIR` patched to an empty temp dir: `test_defaults_resolve_to_favorites` (queries `["nemotron ultra","kimi","glm"]`, kimi model `moonshotai/kimi-k3.1-pro`); `test_unresolvable_favorite_is_dropped` (favorites file `"kimi\nnonexistent\n"` → only kimi); `test_empty_favorites_file_gives_empty_list`; `test_others_exclude_favorites` (kimi and glm absent from `others`, `gemma` present, `meta` absent because not in `KNOWN_FAMILIES`); `test_nemotron_variants` (with defaults `nemotron` is excluded from `others`; with favorites file `"kimi\n"` it is present and its `variants` queries include `"nemotron ultra"`); `test_output_is_json_with_unicode` (`json.dumps(..., ensure_ascii=False)` round-trips through `json.loads`).
- [ ] **Step 2: Run** `python -m unittest tests.test_free_models.Picker -v`; Expected: FAIL.
- [ ] **Step 3: Implement** `VARIANTS`, `build_picker` and the `--picker` branch; set `VERSION = "1.1.0"`.
- [ ] **Step 4: Run** the full suite; Expected: all pass.

### Task 4: Skill flow, docs, manifests, changelog

**Files:**
- Modify: `skills/free/SKILL.md`, `README.md`, `.claude-plugin/plugin.json` (version `1.1.0`), `.claude-plugin/marketplace.json` (version `1.1.0`, description unchanged)
- Create: `CHANGELOG.md`

**Interfaces:** Consumes the CLI contract from Tasks 2–3.

- [ ] **Step 1: SKILL.md** — update `argument-hint`, "Arguments" and "Listing" sections:
  - Empty `$ARGUMENTS` → run `--picker` and follow the picker flow below. The full English table moves to `list` (`/free list`); keep its current rules intact.
  - Remove the rule "Do not use a multiple-choice widget with more than 4 models" and replace it with the flow:
    1. `AskUserQuestion` #1, `multiSelect: true`: one option per entry in `favorites` (label = `query`, description = `provider/model`) + a final option "Others…". If `favorites` is empty, go straight to step 2.
    2. If "Others…": ask in pages of 3 families + "More…" (when ≤4 remain, show them all); `multiSelect: true`.
    3. For a chosen family whose `variants` is non-empty, ask which variant (≤4 options, family default first).
    4. Ask the prompt in plain text unless `$ARGUMENTS` already had one; then run as usual (several models → parallel, compare).
  - Add a "Favorites" section: `--fav`, `--fav add <family>`, `--fav remove <family>`; Claude runs these when the user says "add kimi to favourites"; never reads the file.
  - Add the session rule: after the start-of-session "Yes", the picked model(s) become the session default for later free-model requests, used only when the user asks.
- [ ] **Step 2: README** — install (`/plugin install freellm@claude-free-models`, then `/free`), usage table (`/free`, `/free list`, `/free kimi <prompt>`, `/free 4 and 9 <prompt>`), a "Favorites" section, `--fav`/`--picker` in the CLI examples, update the optional `CLAUDE.md` snippet to mention the picker, note that the long form is `/freellm:free`.
- [ ] **Step 3: CHANGELOG.md** — Keep a Changelog style; `## 1.1.0 - 2026-12-11`: Changed (skill renamed `free-models` → `free`; `/freellm:free-models` no longer exists, use `/free` or `/freellm:free`; bare `/free` now opens the picker, table moved to `/free list`), Added (`--fav`, `--picker`, favorites file, click picker). `## 1.0.0` initial release.
- [ ] **Step 4: Verify** — full test suite passes; `python skills/free/scripts/free_models.py --version` → `free-models 1.1.0`; `claude plugin validate .` if available (otherwise check both JSON files parse with `python -m json.tool`); `grep -rn "freellm:free-models" .` outside `docs/` and `CHANGELOG.md` returns nothing.

### Task 5: Owner's global CLAUDE.md (needs the owner's OK first)

**Files:** `C:\Users\monke\.claude\CLAUDE.md` (outside the repo)

- [ ] **Step 1: Ask the owner** to confirm editing the file (show the exact diff: skill `free-models` → `free`; the "Sí" branch → "load skill `free`, run its picker flow, remember the chosen model(s) as session default; use only when asked").
- [ ] **Step 2: Apply** the approved edit and report it. Nothing else in that file changes.

### Task 6: Final check (not a feature)

- [ ] Run the full suite; start the picker once against the live catalogues (`--picker`) only if the owner has enabled free models this session; otherwise state that the live flow was not exercised.

---

Self-review: every spec section maps to a task (rename → 1, favorites/`--fav` → 2, `--picker` → 3, skill flow/docs/changelog/version → 4, global CLAUDE.md → 5). Names are consistent across tasks (`load_favorites`, `change_favorite`, `build_picker`, `VARIANTS`).
