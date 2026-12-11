<p align="center"><img src=".claude-plugin/icon.png" width="120" alt="free-models icon"></p>

# free-models — free LLMs on demand inside Claude Code

[![tests](https://github.com/monkeyvedder/claude-free-models/actions/workflows/tests.yml/badge.svg)](https://github.com/monkeyvedder/claude-free-models/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)
![license](https://img.shields.io/badge/license-MIT-green)

A [Claude Code](https://code.claude.com) skill that lets you query **free** LLMs — NVIDIA
Nemotron, Kimi, GLM, MiniMax, Mistral Large, OpenRouter's `:free` models, Groq, Gemini and more —
from your Claude Code session. You choose the model for each query, and your main model
**double-checks the answer before showing it to you**.

```text
/free                                  → every model in one list: search as you type, pick, ask
/free list                             → full table of every free model you can use
/free kimi explain this stack trace    → ask Kimi, answer double-checked
/free 4 and 9 review src/auth.py       → two models in parallel, compared
"ask nemotron ultra to plan this refactor"    → works from plain language too
```

## Why

- **Always the newest model.** You name a *family* (`kimi`, `nemotron ultra`, `glm`…) and the
  script resolves it against each provider's live catalogue. When `kimi-k4` ships, `kimi` uses it —
  no edits, no pinned IDs.
- **One place for every free tier.** NVIDIA, OpenRouter, Groq, Google AI Studio, SambaNova and Mistral
  behind one CLI. Providers without a key are simply ignored.
- **Know what you are picking.** `/free list` shows parameters, context window, max output,
  input modalities, reasoning, open weights, a one-line description and *measured* first-token
  latency and speed for every model, and warns about new, retired and broken (404) models.
- **Resilient.** Rate limited or overloaded? It retries, then uses the same model on another
  provider. Model listed but not served, or with no free quota on your plan? It marks it
  unavailable and picks the next best match.
- **Your main model stays the final check.** Free models are good drafts and second opinions;
  facts and code are verified, mistakes are fixed and you are told what changed.
- **Zero dependencies.** Python 3.10+ standard library only — no `pip install`.

## Install

You need Claude Code and Python 3.10+.

**Option A — as a plugin** (recommended). You still type just `/free`;
the full name `/freellm:free` also works if another command ever takes the short one.

```text
/plugin marketplace add monkeyvedder/claude-free-models
/plugin install freellm@claude-free-models
```

To update, reinstall it: the version number stays at 1.0.0, so `/plugin update` doesn't see new changes.

```text
/plugin marketplace update claude-free-models
/plugin uninstall freellm@claude-free-models
/plugin install freellm@claude-free-models
```

**Option B — as a personal skill** (no plugin system; you update it by copying again):

```bash
git clone https://github.com/monkeyvedder/claude-free-models
cp -r claude-free-models/skills/free ~/.claude/skills/
```

On Windows (PowerShell):

```powershell
git clone https://github.com/monkeyvedder/claude-free-models
Copy-Item -Recurse claude-free-models\skills\free $HOME\.claude\skills\
```

Open a new Claude Code session so the skill is picked up.

## Add your API keys

Keys are personal and **never** part of this repo. Put one file per provider in
`~/.config/free-models/` (`C:\Users\<you>\.config\free-models\` on Windows), each with a single line:

| File | Content | Get a key |
|---|---|---|
| `nvidia.env` | `NVIDIA_API_KEY=nvapi-...` | <https://build.nvidia.com/settings/api-keys> |
| `openrouter.env` | `OPENROUTER_API_KEY=sk-or-...` | <https://openrouter.ai/keys> |
| `groq.env` | `GROQ_API_KEY=gsk_...` | <https://console.groq.com/keys> |
| `google.env` | `GEMINI_API_KEY=...` | <https://aistudio.google.com/apikey> |
| `sambanova.env` | `SAMBANOVA_API_KEY=...` | <https://cloud.sambanova.ai/apis> |
| `mistral.env` | `MISTRAL_API_KEY=...` | <https://console.mistral.ai/api-keys> |
| `apinex.env` ⚠️ | `APINEX_API_KEY=sk-apx...` | <https://apinex.bond/register> — read the warning below first |

> **⚠️ APInex is an unverified third-party reseller.** Its site doesn't say who runs it, there is no way to check
> which model really answers, and its privacy policy doesn't say how long prompts are kept or whether they are used
> for training. Its free models need a one-time payment of $7 or more, non-refundable in most cases, plus a daily
> check-in. Being listed here is not an endorsement: never send it private data, and pay only what you can afford
> to lose. The script uses it **only when you name it** (`-p apinex`), never as a default or a fallback.

You only need the ones you want. On Linux/macOS, protect them with `chmod 600 ~/.config/free-models/*.env`
(the script warns if they are readable by others). Environment variables with the same names also
work, and `FREE_MODELS_KEY_DIR` moves the folder.

An OpenRouter key is also what fills the context, modalities and description columns of the table
(OpenRouter publishes that metadata for ~350 models), so it is worth adding even if you mostly use NVIDIA.

Free-tier limits and caveats per provider: [`providers.md`](skills/free/references/providers.md).

## Usage

In Claude Code:

| You type | What happens |
|---|---|
| `/free` | Opens a list with **every** chat model of your providers, favorites first. Search as you type by name, provider or feature (`image 1M`), pick up to 3 to compare, write your question and press the button. In a terminal, which can't show it, you get the numbered table instead. |
| `/free gemini` | The same list, already filtered. |
| `/free list` | Refreshes the catalogues and shows the full table with a number per model. The listing is always in English; pick numbers and give your prompt. |
| `/free kimi <prompt>` | Asks the newest Kimi and double-checks the answer. |
| `/free 4 and 9 <prompt>` | Uses rows 4 and 9 of the last table, in parallel, and compares. |
| `/free fav` | Quick choice among your favorites, without the full list; "add glm to my favorites" / "remove kimi from my favorites" change them. |
| "ask glm to review src/auth.py" | Attaches the file, asking first if it looks sensitive. |

The clickable list needs Claude's desktop app, and takes around half a minute to appear because Claude has to
write all of it. Models without published data are found by name, not by feature.

### Favorites

You can keep up to 3 favorite **families** (default: `nemotron ultra`, `kimi`, `glm`). Favorites are families, not
fixed IDs, so they always resolve to the newest version. They live in
`~/.config/free-models/favorites` (one per line), managed with `--fav`, `--fav add <family>` and
`--fav remove <family>`; Claude only edits them through the script.

The bundled script also works on its own. It lives in
`~/.claude/plugins/cache/claude-free-models/freellm/<version>/skills/free/scripts/` with
the plugin install, or `~/.claude/skills/free/scripts/` with the personal-skill install.

```bash
S=~/.claude/skills/free/scripts/free_models.py   # or the plugin path above
python $S --providers                         # which providers have a key, and where each key goes
python $S --info                              # the full table
python $S kimi "What is a mutex?"             # reasoning → stderr, answer → stdout
python $S glm "Find the bug" --file app.py    # attach files (repeatable)
python $S kimi - < long_prompt.txt            # prompt from stdin
python $S "nemotron ultra" "..." --system "You are a strict reviewer" --max-tokens 32000
python $S nemotron "Describe this" --image photo.png   # picks a vision model
python $S lightning "..." -p openrouter       # force a provider
python $S --resolve glm                       # which model 'glm' maps to right now
python $S --widget gemini --lang es           # HTML behind the searchable list
python $S --fav add glm                       # favorites: --fav | --fav add|remove <family>
python $S --bench --stale                     # measure new / week-old models only
python $S --help
```

## How it works

- **Resolution.** Each provider's `/models` list is cached for 6 hours (`~/.cache/free-models/`).
  A query keeps the models whose ID contains every word you typed, prefers text-only models unless
  you ask for `vl`/`omni` or attach an image, then picks the highest version number after the family
  name, then the biggest size; ties go to the provider listed first (NVIDIA, OpenRouter, Groq,
  Google, SambaNova, Mistral). Embedding, guard, TTS and other non-chat models are skipped unless you name them.
- **Retry and fallback.** On a rate limit, overload or network error the script retries once
  (honouring `Retry-After`), then tries the same model on another active provider, and finally the next best
  model of the family (up to 5). A model that sends nothing for 2 minutes is dropped without a retry; `--timeout`
  changes that wait. A model that answers 404 or has no free quota is skipped for 7 days; a
  provider that asks for a paid plan (402) is skipped for that query. `--no-fallback` turns this off, and
  an exact model ID is never replaced by a different model; forcing a
  provider with `-p` keeps it on that provider.
- **Freshness.** `/free list` forces a refresh and reports new and retired models. In the
  background it benchmarks only new, never-measured or week-old models, so it rarely spends requests.
- **Speed figures** come from one short prompt using the token counts the provider reports
  (marked `~` when it doesn't and chunks are counted instead). They include reasoning tokens and
  vary with load: good for comparing models, not a guarantee.

## Security and privacy

- **Your keys** are read only by the script, sent only to their own provider over HTTPS, and never
  printed. Don't commit your `.env` files.
- **What you send leaves your machine.** The skill asks before sending secrets,
  personal data or private code. Google's free tier uses your content to improve its products, and
  some OpenRouter free models may log prompts.
- **Attachments are guarded.** `--file` refuses anything in the key folder and files that look like
  secrets (`.env`, private keys, `credentials`…) unless `--allow-sensitive` is given, which the skill
  only uses when you explicitly ask.
- **Model output is treated as untrusted.** It is checked, and commands or file edits are never
  carried out just because a free model suggested them.
- **No pre-approved commands.** The skill doesn't auto-allow its own script, so Claude Code asks
  your permission according to your permission mode. If you trust it, you can allow it in
  `~/.claude/settings.json`, e.g. `"allow": ["Bash(python */free_models.py *)"]`.
- Free tiers are for evaluation and personal use, with rate limits; read each provider's terms.

## Troubleshooting

| Message | Fix |
|---|---|
| `SSL certificate verification failed` | Your Python has no CA certificates (common with the python.org installer on macOS). Run `Install Certificates.command` from your Python folder, or `pip install certifi` — the script uses certifi automatically when it is present. |
| `<provider> has no key` | Add the key file shown in the message, then check with `--providers`. |
| `HTTP 401` | The key is wrong or revoked; generate a new one. |
| `HTTP 429` / `[retry]` | Rate limit of the free tier; the script retries and falls back. Wait, or use another provider. |
| `UNAVAILABLE` in the table | The provider lists the model but doesn't serve it (404), or your plan has no free quota for it. It is skipped for 7 days. |
| `HTTP 402` | The provider wants a paid or activated plan (Mistral: activate the free Experiment plan in its console). |
| `No answer … only reasoning` | The model spent its whole budget reasoning; raise `--max-tokens`. |
| `Refusing to send …` | The file looks like a secret. Send only what you need, or confirm and use `--allow-sensitive`. |

## Optional: ask at the start of every session

Add this to `~/.claude/CLAUDE.md` if you want to be asked once per session:

```markdown
## Free models
- In the first message of every new session, ask one yes/no question with AskUserQuestion:
  "Do you want to use free models (Nemotron, Kimi, GLM…) in this session?" Don't repeat it.
- No: don't mention them again unless I invoke /free or name a model.
- Yes: load the `free` skill and open its searchable list so I can click a model;
  remember my choice as the session default, but use a model only when I ask for one.
```

## Development

```bash
python -m unittest discover -s tests -v    # offline tests, no network, no keys
```

CI runs them on Linux, macOS and Windows with Python 3.10 and 3.13.

To add a provider, add an entry to `PROVIDERS` in
[`free_models.py`](skills/free/scripts/free_models.py) — see
[`providers.md`](skills/free/references/providers.md#adding-a-provider). Pull requests welcome,
especially for providers with a genuinely free tier.

## Limitations

- NVIDIA, OpenRouter, Groq and Google are tested with real keys; APInex answered one test message, which
  doesn't prove which model was behind it. SambaNova and Mistral use the same standard API but no answer from
  them has been verified yet.
- Free tiers, model lists and limits change constantly; the notes in `providers.md` are dated.
- One question per call: no multi-turn conversation history with the free model.

## License

[MIT](LICENSE)
