# Changelog

## 1.0.0 - 2026-12-11

Initial release.

- `/free` (long form `/freellm:free`): click-to-pick selector built on `AskUserQuestion`. Your favorites
  first (multi-select to compare), then "Others…" paged by family, then a variant question when a family
  has several (e.g. Nemotron).
- Favorites: up to 3 families (default `nemotron ultra`, `kimi`, `glm`) stored in
  `~/.config/free-models/favorites`, managed with `--fav`, `--fav add <family>`, `--fav remove <family>`.
- `/free list`: full table of every free model. `/free <family> <prompt>`: query a family directly.
- Newest version of each family resolved from the providers' live catalogues; retries and fallback to
  another provider; every answer double-checked before it is shown.
- `--picker`: JSON used by the selector.
- Providers: NVIDIA, OpenRouter, Groq, Google AI Studio, SambaNova and Mistral (`mistral.env`, `MISTRAL_API_KEY`,
  free "Experiment" plan; Mistral may train on requests made under that plan).
- Models listed but not usable on the free plan (404, or a 429 with `limit: 0`) are marked unavailable
  and the family resolves to the next best one, without waiting for a retry.
- OCR models (e.g. `mistral-ocr-*`) are no longer picked as chat models unless named.
