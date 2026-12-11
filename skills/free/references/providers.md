# Providers

Checked on **2026-12-10** against each provider's own documentation. Free tiers change often —
verify on the provider's site before relying on a limit.

| Provider | Key variable | Get a key | Free tier | Caveats |
|---|---|---|---|---|
| `nvidia` | `NVIDIA_API_KEY` | <https://build.nvidia.com/settings/api-keys> | Hosted NIM endpoints for prototyping, no card. ~40 requests/min (reported by users; NVIDIA does not publish it). | Evaluation and prototyping only, not production. Some catalogue entries are listed but return 404 — `--bench` detects them. |
| `openrouter` | `OPENROUTER_API_KEY` | <https://openrouter.ai/keys> | Only models whose ID ends in `:free`, plus the `openrouter/free` router. 20 requests/min; 50/day, or 1000/day once you have bought 10 credits. | The script hides paid models unless you pass `--paid`. Some free models may log prompts — read each model's page. |
| `groq` | `GROQ_API_KEY` | <https://console.groq.com/keys> | Free plan with per-model rate limits (see your console's limits page). | Tested with a real key. |
| `google` | `GEMINI_API_KEY` | <https://aistudio.google.com/apikey> | Gemini Flash / Flash-Lite models are free of charge. | **Free-tier content is used to improve Google's products.** Pro models are not free. |
| `sambanova` | `SAMBANOVA_API_KEY` | <https://cloud.sambanova.ai/apis> | Free while no payment method is linked: a couple of preview models, 20 requests/min and 20/day. | Preview models may be removed at short notice. Not tested end to end by the author. |
| `mistral` | `MISTRAL_API_KEY` | <https://console.mistral.ai/api-keys> | The "Experiment" plan is free: activate it on the subscription page of La Plateforme. Third-party guides say it needs a verified phone number, not a card, and give rate limits of roughly 1 request/second; Mistral publishes no fixed figure. | **Per Mistral's help center, requests under the Experiment plan may be used to train its models.** Not tested end to end by the author. |
| `apinex` ⚠️ | `APINEX_API_KEY` | <https://apinex.bond/register> | IDs starting with `free/`: 25M tokens/day (multiplied by a per-model weight) after a one-time payment of $7 or more, with a daily check-in; 15 requests/min. | **Unverified reseller, used only with `-p apinex`.** Checked on 2026-12-22: the legal pages name no company or country, the domain dates from August 2026, payments are non-refundable in most cases, the origin of the models is not explained, and the privacy policy gives no retention period or training policy for prompts. Without a key its firewall answers 403; with one, `free/kimi-k3` answered one test message, which doesn't prove which model was behind it. |

Left out on purpose: **Cerebras** (its docs say there is no renewing free tier, only a $5 trial
that expires after 30 days and needs a card) and **GitHub Models** (retired; GitHub's changelog of
2026-08-09 says it is gone).

## Key files

```
~/.config/free-models/
├── nvidia.env       NVIDIA_API_KEY=nvapi-...
├── openrouter.env   OPENROUTER_API_KEY=sk-or-...
└── groq.env         GROQ_API_KEY=gsk_...
```

On Windows, `~` is `C:\Users\<you>`. Set `FREE_MODELS_KEY_DIR` to use another folder. An
environment variable with the same name as the key overrides the file.

## Adding a provider

Any OpenAI-compatible API works: add an entry to `PROVIDERS` in `scripts/free_models.py` with
`base` (API base URL), `key` (variable name), `url` (where to get a key) and `note`. Optional:
`free_suffix` or `free_prefix` to keep only IDs with that ending or beginning, `explicit` to use the
provider only when it is named with `-p`, `caution` to show a risk notice, `strip` to remove a prefix from model IDs.

## Sources

- NVIDIA API docs: <https://docs.api.nvidia.com/>
- OpenRouter limits: <https://openrouter.ai/docs/api-reference/limits>
- Groq rate limits: <https://console.groq.com/docs/rate-limits>
- Gemini API pricing: <https://aistudio.google.com/docs/pricing>
- SambaNova rate limits: <https://docs.sambanova.ai/docs/en/models/rate-limits>
- Mistral Experiment plan: <https://help.mistral.ai/en/articles/450104-how-can-i-try-the-api-for-free-with-the-experiment-plan>
- GitHub Models retirement: <https://github.blog/changelog/2026-08-09-github-models-is-now-retired/>
- Cerebras rate limits: <https://inference-docs.cerebras.ai/support/rate-limits>
- APInex terms, privacy and free tier: <https://apinex.bond/legal/terms>, <https://apinex.bond/legal/privacy>,
  <https://apinex.bond/models/free-kimi-k3>
