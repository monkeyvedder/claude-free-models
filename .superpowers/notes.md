Query free LLMs from Claude Code with a single short command, always the newest version of each family, with every answer double-checked before it is shown.

**Highlights**
- **`/free`** (long form `/freellm:free`): click-to-pick selector built on `AskUserQuestion`. Your favorite families come first (tick several to compare them in parallel), then "Others…" paged by family, then a variant question when a family has several (e.g. Nemotron).
- **Favorites**: up to 3 families (default `nemotron ultra`, `kimi`, `glm`), stored as families, never pinned IDs, so they always resolve to the newest version. Manage them with `--fav`, `--fav add <family>`, `--fav remove <family>`.
- `/free list` shows the full table: parameters, context, max output, modalities, reasoning, open weights, a one-line description and measured first-token latency and speed. `/free kimi <prompt>` queries a family directly.
- Pick a model by family (`kimi`, `glm`, `nemotron ultra`…); the newest version is resolved from each provider's live catalogue. Providers: NVIDIA, OpenRouter (`:free` models), Groq, Google AI Studio, SambaNova, each active once you add your own key.
- Resilient calls: retries on rate limits and overload, falls back to the same model on another provider, skips models that are listed but return 404.
- Security: keys never printed and only sent to their own provider; attachments that look like secrets are refused; model output is treated as untrusted; no pre-approved commands.
- No dependencies: Python 3.10+ standard library only. Offline test suite runs in CI on Linux, macOS and Windows.

**Install**: `/plugin marketplace add monkeyvedder/claude-free-models` then `/plugin install freellm@claude-free-models`, or copy `skills/free` to `~/.claude/skills/`. See the README and CHANGELOG.
