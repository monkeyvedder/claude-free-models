# Changelog

## 1.0.0 - 2026-12-11

Initial release.

- `/free` (long form `/freellm:free`): a list with every chat model, favorites first, with search as you type and up
  to 3 picks to compare (`--widget`, in English or Spanish). In a terminal, the numbered table takes its place.
- `/free fav`: quick choice among the favorites.
- Favorites: up to 3 families (default `nemotron ultra`, `kimi`, `glm`) stored in
  `~/.config/free-models/favorites`, managed with `--fav`, `--fav add <family>`, `--fav remove <family>`.
- `/free list`: full table of every free model. `/free <family> <prompt>`: query a family directly.
- Newest version of each family resolved from the providers' live catalogues; retries and fallback to
  another provider; every answer double-checked before it is shown.
- Providers: NVIDIA, OpenRouter, Groq, Google AI Studio, SambaNova and Mistral (`mistral.env`, `MISTRAL_API_KEY`,
  free "Experiment" plan; Mistral may train on requests made under that plan).
- Fallback: when a model is overloaded, times out or is not usable, the script tries the same model on another
  provider and then the next best one of the family. A provider answering 402 is skipped for that query.
  The wait for a silent model is 2 minutes (`--timeout` changes it).
- Models that answer 404 or have no free quota (429 with `limit: 0`) are hidden for 7 days, and the table says why.
- Dropped connections are retried; answers that are empty or cut off by `--max-tokens` are reported.
- OCR, live, transcription, robotics and media models are not picked as chat models unless named.
- `--file` and `--image` refuse the API key folder and files that look like secrets; `--image` only sends real
  PNG, JPEG, GIF or WebP files.
- APInex (`apinex.env`, `APINEX_API_KEY`), an unverified reseller: used only when named with `-p apinex`, always with
  a risk notice.
