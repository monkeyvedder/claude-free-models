# Short command name + click-to-pick model selector — design

Date: 2026-12-11 · Status: draft, awaiting approval · Size: small change

## Intent
Typing `/freellm:free-models` is long, and naming a model by hand every time is friction. The owner wants
(1) a shorter command and (2) to choose the model with clicks, both after answering "yes" at session start
and when running the command with no arguments.

## Goals
- Skill renamed `free-models` → `free`: `/free` (long form `/freellm:free`). Plugin name `freellm` stays,
  so `/plugin install freellm@claude-free-models` keeps working.
- Picker built on `AskUserQuestion`: **favorites + "Others"**.
  - Question 1: up to 3 favorite families + "Others…" (4 options is the tool's limit). `multiSelect` on, so
    picking several favorites runs them in parallel and compares (existing behaviour).
  - "Others…": paged question, 3 families per page + "More…"; then a variant question only when the family has
    several relevant variants (e.g. Nemotron Ultra / Lightning / VL), otherwise the default pick is used.
  - The user then types the prompt in plain text (or it came in `$ARGUMENTS`).
- Favorites hold **families, not pinned IDs**, so "always the newest version" still holds.
- Favorites are managed only through the script: `--fav` (list), `--fav add <family>`, `--fav remove <family>`.
  Stored in `~/.config/free-models/favorites` (same folder, honours `FREE_MODELS_KEY_DIR`). Claude never reads the
  file directly (that folder is off-limits); it uses the CLI.
- New `--picker` command prints JSON (`favorites`, `pages` of families, variants per family, availability) so the
  skill only maps it onto `AskUserQuestion`, with no model logic in the prompt.
- Default favorites when none are set: `nemotron ultra`, `kimi`, `glm`, filtered to what is currently available.
- After "Yes" at session start the picked model(s) become the session's default for later free-model requests;
  they are still used only when the user asks for one.

## Non-goals / anti-goals
- No terminal TUI (Bash in Claude Code is non-interactive).
- No automatic use of free models without the user asking; no change to safety/review rules.
- No pinned model IDs; no multi-turn conversations.

## Approaches considered
1. **Favorites + Others (chosen by the owner)** — 1 click for the usual models; needs a small favorites store.
2. Always two steps (family, then variant) — zero config, always 2 clicks.
3. Dynamic "top 4 by measured speed" — no config, but unstable and ignores personal preference.

## Constraints
- `AskUserQuestion`: max 4 options/question, 4 questions/call; "Other" is added by the tool.
- Python 3.10+, stdlib only; tests offline (`python -m unittest discover -s tests`).
- Existing installs: `/freellm:free-models` stops existing after the rename (v1.0.0 is days old; noted in the changelog).

## Changes
- `skills/free-models/` → `skills/free/` (`name: free`); update `SKILL.md` (remove the "no widget over 4 models"
  rule, describe the picker flow, `${CLAUDE_SKILL_DIR}` paths unaffected), README (install, usage, paths, optional
  CLAUDE.md snippet), `plugin.json`/`marketplace.json` description + version 1.1.0, CI path references.
- `free_models.py`: `--fav`, `--picker`; tests for favorites load/save/validation and picker JSON shape.
- New `CHANGELOG.md` (1.1.0: rename, picker, favorites).
- Outside the repo (owner's `~/.claude/CLAUDE.md`): rename `free-models` → `free` and point the "Yes" branch at
  the picker instead of "show families". Done only with the owner's OK at that step.

## Left to the builder
Exact JSON schema of `--picker`, page size details, favorites file format (one family per line), validation of
unknown families, wording of option descriptions (speed/context from existing table data when cached).
