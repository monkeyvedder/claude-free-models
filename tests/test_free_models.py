"""Offline tests for free_models.py (standard library only): python -m unittest discover -s tests -v"""
import importlib.util
import http.client
import io
import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "free" / "scripts" / "free_models.py"
spec = importlib.util.spec_from_file_location("free_models", SCRIPT)
fm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fm)

NVIDIA = [
    "nvidia/nemotron-3.5-super-vl-120b-a12b", "nvidia/nemotron-3.5-lightning-30b-a3b",
    "nvidia/nemotron-3.5-bolt-e4b", "nvidia/nemotron-3-ultra-550b-a55b",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning", "nvidia/nemotron-3.5-embed-8b",
    "nvidia/llama-3.1-nemotron-safety-guard-8b-v3", "moonshotai/kimi-k3.1-pro",
    "moonshotai/kimi-k2-instruct-0905", "moonshotai/kimi-k2.5", "z-ai/glm-5.3-flash",
    "google/gemma-3-12b-it", "google/gemma-3-4b-it",
]
OPENROUTER = [
    "nvidia/nemotron-3.5-lightning:free", "nvidia/nemotron-3.5-super-vl:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free", "meta/muse-ember-1.1:free", "openrouter/free",
]


class Resolution(unittest.TestCase):
    def test_newest_version_wins_over_dates_and_older_majors(self):
        self.assertEqual(fm.best("kimi", {"nvidia": NVIDIA}), ("nvidia", "moonshotai/kimi-k3.1-pro"))

    def test_bare_family_prefers_text_only_models(self):
        self.assertEqual(fm.best("nemotron", {"nvidia": NVIDIA})[1], "nvidia/nemotron-3.5-lightning-30b-a3b")

    def test_vision_when_asked_or_with_image(self):
        self.assertEqual(fm.best("nemotron vl", {"nvidia": NVIDIA})[1], "nvidia/nemotron-3.5-super-vl-120b-a12b")
        self.assertEqual(fm.best("vl", {"nvidia": NVIDIA})[1], "nvidia/nemotron-3.5-super-vl-120b-a12b")
        self.assertEqual(fm.best("nemotron", {"nvidia": NVIDIA}, image=True)[1],
                         "nvidia/nemotron-3.5-super-vl-120b-a12b")

    def test_variant_words_and_aliases(self):
        self.assertEqual(fm.best("nemotron ultra", {"nvidia": NVIDIA})[1], "nvidia/nemotron-3-ultra-550b-a55b")
        self.assertEqual(fm.best("ultra", {"nvidia": NVIDIA})[1], "nvidia/nemotron-3-ultra-550b-a55b")
        self.assertEqual(fm.best("lightning", {"nvidia": NVIDIA})[1], "nvidia/nemotron-3.5-lightning-30b-a3b")

    def test_bigger_size_breaks_version_ties(self):
        self.assertEqual(fm.best("gemma", {"nvidia": NVIDIA})[1], "google/gemma-3-12b-it")

    def test_non_chat_models_excluded_unless_named(self):
        self.assertNotIn("embed", fm.best("nemotron", {"nvidia": NVIDIA})[1])
        self.assertEqual(fm.best("nemotron embed", {"nvidia": NVIDIA})[1], "nvidia/nemotron-3.5-embed-8b")

    def test_ocr_models_are_not_chat(self):
        mistral = ["mistral-ocr-4", "mistral-large-3", "mistral-small-3.2", "mistral-embed", "mistral-moderation-2"]
        self.assertEqual(fm.best("mistral", {"mistral": mistral})[1], "mistral-small-3.2")
        self.assertEqual(fm.best("mistral ocr", {"mistral": mistral})[1], "mistral-ocr-4")

    def test_live_and_media_models_are_not_chat(self):
        google = ["gemini-4-live", "gemini-3.5-transcribe", "gemini-nano-banana-3", "gemini-robotics-er-2-preview",
                  "gemini-2.5-computer-use-preview-10-2025", "gemini-2.5-flash"]
        self.assertEqual(fm.best("gemini", {"google": google})[1], "gemini-2.5-flash")
        self.assertEqual(fm.best("gemini live", {"google": google})[1], "gemini-4-live")

    def test_exact_id_and_no_match(self):
        self.assertEqual(fm.best("z-ai/glm-5.3-flash", {"nvidia": NVIDIA}), ("nvidia", "z-ai/glm-5.3-flash"))
        self.assertIsNone(fm.best("does-not-exist", {"nvidia": NVIDIA}))

    def test_ties_go_to_the_first_provider(self):
        cats = {"nvidia": NVIDIA, "openrouter": OPENROUTER}
        self.assertEqual(fm.best("nemotron ultra", cats)[0], "nvidia")
        cats = {"openrouter": OPENROUTER, "nvidia": NVIDIA}
        self.assertEqual(fm.best("nemotron ultra", cats)[0], "openrouter")

    def test_unavailable_models_are_skipped(self):
        for err in ("NotFoundError", "NoQuotaError"):
            bench = {"nvidia/google/gemma-3-12b-it": {"err": err, "t": time.time()}}
            with mock.patch.object(fm, "load_bench", return_value=bench), \
                    mock.patch.object(fm, "catalog", return_value=NVIDIA):
                self.assertEqual(fm.pick("gemma", ["nvidia"])[1], "google/gemma-3-4b-it")

    def test_unavailable_marks_expire(self):
        old = time.time() - (fm.STALE_DAYS + 1) * 86400
        bench = {"nvidia/google/gemma-3-12b-it": {"err": "NotFoundError", "t": old}}
        with mock.patch.object(fm, "load_bench", return_value=bench), \
                mock.patch.object(fm, "catalog", return_value=NVIDIA):
            self.assertEqual(fm.pick("gemma", ["nvidia"])[1], "google/gemma-3-12b-it")

    def test_equivalents_across_providers_respect_size(self):
        cats = {"nvidia": NVIDIA, "openrouter": OPENROUTER}
        self.assertEqual(fm.equivalents("nvidia", "nvidia/nemotron-3-ultra-550b-a55b", cats),
                         [("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free")])
        self.assertEqual(fm.equivalents("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b", cats),
                         [("openrouter", "nvidia/nemotron-3.5-lightning:free")])
        self.assertEqual(fm.equivalents("nvidia", "google/gemma-3-12b-it",
                                        {"x": ["google/gemma-3-4b-it"]}), [])


class Helpers(unittest.TestCase):
    def test_params(self):
        self.assertEqual(fm._params("nvidia/nemotron-3-ultra-550b-a55b"), "550B (55B active)")
        self.assertEqual(fm._params("mistralai/mistral-large-4-1t-a52b"), "1T (52B active)")
        self.assertEqual(fm._params("nvidia/nemotron-3.5-bolt-e4b"), "4B")
        self.assertEqual(fm._params("moonshotai/kimi-k3.1-pro"), "—")

    def test_openrouter_keeps_only_free_models(self):
        ids = ["a/x:free", "a/y", "openrouter/free"]
        self.assertEqual(fm._filter(ids, fm.PROVIDERS["openrouter"], paid=False), ["a/x:free", "openrouter/free"])
        self.assertEqual(fm._filter(ids, fm.PROVIDERS["nvidia"], paid=False), ids)

    def test_metadata_matches_name_variants(self):
        meta = {"nvidia/nemotron-3.5-lightning": {"ctx": 1}, "mistralai/mistral-large-4-0": {"ctx": 2},
                "stepfun/step-5": {"ctx": 3}}
        self.assertEqual(fm.find_meta("nvidia/nemotron-3.5-lightning-30b-a3b", meta), {"ctx": 1})
        self.assertEqual(fm.find_meta("mistralai/mistral-large-4-1t-a52b", meta), {"ctx": 2})
        self.assertEqual(fm.find_meta("stepfun-ai/step-5-preview", meta), {"ctx": 3})
        self.assertIsNone(fm.find_meta("poolside/laguna-xs-2.1", meta))

    def test_short_description(self):
        text = "A [great](/x) model. Second sentence."
        self.assertEqual(fm._short_desc(text), "A great model.")

    def test_nemotron_sampling_and_thinking(self):
        body = fm.build_body("nvidia/nemotron-3-ultra-550b-a55b", "hi", system="be brief")
        self.assertEqual(body["messages"][0], {"role": "system", "content": "be brief"})
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": True})
        self.assertNotIn("chat_template_kwargs", fm.build_body("moonshotai/kimi-k3.1-pro", "hi"))


class Attachments(unittest.TestCase):
    def test_secrets_and_key_folder_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            for name in (".env", "id_rsa", "server.pem", "credentials.json"):
                path = Path(d) / name
                path.write_text("secret")
                with self.assertRaises(SystemExit):
                    fm.read_attachment(str(path), allow_sensitive=False)
            keydir = Path(d) / "keys"
            keydir.mkdir()
            (keydir / "notes.txt").write_text("x")
            with mock.patch.object(fm, "KEY_DIR", keydir), self.assertRaises(SystemExit):
                fm.read_attachment(str(keydir / "notes.txt"), allow_sensitive=True)

    def test_images_get_the_same_checks_as_files(self):
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 8
        with tempfile.TemporaryDirectory() as d:
            keydir = Path(d) / "keys"
            keydir.mkdir()
            (keydir / "shot.png").write_bytes(png)
            (Path(d) / "nvidia.env").write_bytes(png)
            (Path(d) / "notes.png").write_text("KEY=abc")  # not an image, whatever its name says
            (Path(d) / "ok.png").write_bytes(png)
            with mock.patch.object(fm, "KEY_DIR", keydir):
                for bad in (keydir / "shot.png", Path(d) / "nvidia.env", Path(d) / "notes.png", Path(d) / "missing.png"):
                    with self.subTest(bad.name), self.assertRaises(SystemExit):
                        fm.image_part(str(bad), allow_sensitive=False)
                part = fm.image_part(str(Path(d) / "ok.png"), allow_sensitive=False)
            self.assertTrue(part["image_url"]["url"].startswith("data:image/png;base64,"))

    def test_normal_files_are_attached(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "app.py"
            path.write_text("print('hi')")
            prompt = fm.build_prompt("Review", [str(path)], allow_sensitive=False)
            self.assertIn("print('hi')", prompt)
            self.assertTrue(prompt.startswith("Review"))

    def test_stdin_prompt(self):
        with mock.patch.object(sys, "stdin", io.StringIO("from stdin")):
            self.assertEqual(fm.build_prompt("-", [], False), "from stdin")


class FakeResponse:
    def __init__(self, lines):
        self.lines = [l.encode() for l in lines]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self.lines)


class Streaming(unittest.TestCase):
    def test_sse_parsing(self):
        lines = [": OPENROUTER PROCESSING", "",
                 'data: {"choices":[{"delta":{"reasoning":"hmm"}}]}',
                 'data: {"choices":[{"delta":{"content":"Hel"}}]}',
                 'data: {"choices":[{"delta":{"content":"lo"}}]}',
                 'data: {"choices":[],"usage":{"completion_tokens":7}}',
                 "data: [DONE]", 'data: {"choices":[{"delta":{"content":"ignored"}}]}']
        with mock.patch.object(fm, "_request", return_value=FakeResponse(lines)):
            events = list(fm.stream_chat("nvidia", {}))
        self.assertEqual(events, [("delta", {"reasoning": "hmm"}), ("delta", {"content": "Hel"}),
                                  ("delta", {"content": "lo"}), ("usage", {"completion_tokens": 7})])

    def test_fallback_after_404(self):
        calls = []

        def fake_stream(pv, body, timeout=300):
            calls.append(pv)
            if pv == "nvidia":
                raise fm.APIError(404, "not found")
            yield "delta", {"content": "ok"}

        attempts = [("nvidia", "nvidia/x-1"), ("openrouter", "nvidia/x-1:free")]
        with mock.patch.object(fm, "stream_chat", fake_stream), \
                mock.patch.object(fm, "mark_unavailable") as marked, \
                mock.patch("sys.stdout", new_callable=io.StringIO), mock.patch("sys.stderr", new_callable=io.StringIO):
            self.assertEqual(fm.ask(attempts, "hi"), "ok")
        self.assertEqual(calls, ["nvidia", "openrouter"])
        marked.assert_called_once_with("nvidia", "nvidia/x-1", "NotFoundError")

    def test_zero_quota_429_marks_unavailable_without_retrying(self):
        calls = []

        def fake_stream(pv, body, timeout=300):
            calls.append(pv)
            raise fm.APIError(429, "Quota exceeded for metric: free_tier_input_token_count, limit: 0, model: x")
            yield  # pragma: no cover

        with mock.patch.object(fm, "stream_chat", fake_stream), mock.patch.object(fm.time, "sleep") as slept, \
                mock.patch.object(fm, "mark_unavailable") as marked, \
                mock.patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(fm.AttemptsFailed):
            fm.ask([("google", "gemini-4-carbon")], "hi")
        self.assertEqual(calls, ["google"])
        slept.assert_not_called()
        marked.assert_called_once_with("google", "gemini-4-carbon", "NoQuotaError")

    def test_ordinary_429_is_not_zero_quota(self):
        self.assertFalse(fm.APIError(429, "slow down, limit: 20 per minute").no_quota)
        self.assertFalse(fm.APIError(500, "limit: 0").no_quota)

    def test_rate_limit_retries_once_then_falls_back(self):
        calls = []

        def fake_stream(pv, body, timeout=300):
            calls.append(pv)
            if pv == "nvidia":
                raise fm.APIError(429, "slow down", retry_after=1)
            yield "delta", {"content": "ok"}

        with mock.patch.object(fm, "stream_chat", fake_stream), mock.patch.object(fm.time, "sleep"), \
                mock.patch("sys.stdout", new_callable=io.StringIO), mock.patch("sys.stderr", new_callable=io.StringIO):
            fm.ask([("nvidia", "m"), ("openrouter", "m:free")], "hi")
        self.assertEqual(calls, ["nvidia", "nvidia", "openrouter"])

    def test_auth_errors_do_not_fall_back(self):
        def fake_stream(pv, body, timeout=300):
            raise fm.APIError(401, "bad key")
            yield  # pragma: no cover

        with mock.patch.object(fm, "stream_chat", fake_stream), \
                mock.patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit):
            fm.ask([("nvidia", "m"), ("openrouter", "m:free")], "hi")


    def _query(self, stream, cats, query="gemini", **kw):
        """Run a whole query against fake catalogues; returns (answer, models tried, stderr)."""
        tried = []

        def recorded(pv, body, timeout=300):
            tried.append(f"{pv}/{body['model']}")
            yield from stream(pv, body)

        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(fm, "stream_chat", recorded), mock.patch.object(fm.time, "sleep"), \
                mock.patch.object(fm, "live_catalogs", return_value=cats), mock.patch.object(fm, "mark_unavailable"), \
                mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            try:
                fm.query(query, "hi", list(cats), **kw)
            except SystemExit as e:
                return None, tried, str(e)
        return out.getvalue().strip(), tried, err.getvalue()

    def test_overloaded_model_falls_back_to_the_next_of_the_family(self):
        def stream(pv, body):
            if "4" in body["model"]:
                raise fm.APIError(503, "high demand")
            yield "delta", {"content": "ok"}

        cats = {"google": ["gemini-4-hydrogen", "gemini-3.8-flash"]}
        answer, tried, err = self._query(stream, cats)
        self.assertEqual(answer, "ok")
        self.assertEqual(tried, ["google/gemini-4-hydrogen"] * 2 + ["google/gemini-3.8-flash"])
        self.assertIn("[fallback] next best match for 'gemini': google/gemini-3.8-flash", err)
        for query, kw in (("gemini", {"no_fallback": True}), ("gemini-4-hydrogen", {})):
            answer, tried, err = self._query(stream, cats, query, **kw)
            self.assertIsNone(answer)
            self.assertEqual(set(tried), {"google/gemini-4-hydrogen"})
            self.assertIn("503", err)

    def test_billing_error_skips_the_whole_provider(self):
        def stream(pv, body):
            if pv == "mistral":
                raise fm.APIError(402, "You need a subscription")
            yield "delta", {"content": "ok"}

        mistral = ["mistral-medium-3.5", "mistral-small-3"]
        answer, tried, _ = self._query(stream, {"mistral": mistral, "nvidia": ["mistralai/mistral-large-2"]}, "mistral")
        self.assertEqual((answer, tried), ("ok", ["mistral/mistral-medium-3.5", "nvidia/mistralai/mistral-large-2"]))
        answer, tried, err = self._query(stream, {"mistral": mistral}, "mistral")
        self.assertEqual((answer, tried), (None, ["mistral/mistral-medium-3.5"]))
        self.assertIn("402", err)

    def test_timeouts_are_not_retried_on_the_same_model(self):
        def stream(pv, body):
            if "4" in body["model"]:
                raise fm.APIError(0, "timed out", timed_out=True)
            yield "delta", {"content": "ok"}

        _, tried, _ = self._query(stream, {"google": ["gemini-4-hydrogen", "gemini-3.8-flash"]})
        self.assertEqual(tried, ["google/gemini-4-hydrogen", "google/gemini-3.8-flash"])

    def test_keep_alives_do_not_extend_the_wait(self):
        clock = iter(range(0, 10_000, 50))  # 50 s pass between lines
        keep_alive = [": PROCESSING"] * 20
        hello = 'data: {"choices":[{"delta":{"content":"hi"}}]}'
        with mock.patch.object(fm.time, "monotonic", lambda: next(clock)):
            with mock.patch.object(fm, "_request", return_value=FakeResponse(keep_alive + [hello])), \
                    self.assertRaises(fm.APIError) as cm:
                list(fm.stream_chat("nvidia", {}, timeout=120))
            self.assertTrue(cm.exception.timed_out)
            # once the answer has started, slow streams are left alone
            with mock.patch.object(fm, "_request", return_value=FakeResponse([hello] + keep_alive + [hello])):
                self.assertEqual(len(list(fm.stream_chat("nvidia", {}, timeout=120))), 2)

    def test_wait_is_two_minutes_and_configurable(self):
        waits = []

        def stream(pv, body, timeout=None):
            waits.append(timeout)
            yield "delta", {"content": "ok"}

        with mock.patch.object(fm, "stream_chat", stream), mock.patch("sys.stdout", new_callable=io.StringIO), \
                mock.patch("sys.stderr", new_callable=io.StringIO):
            fm.ask([("nvidia", "m")], "hi")
            fm.ask([("nvidia", "m")], "hi", timeout=300)
        self.assertEqual(waits, [120, 300])

    def test_dropped_connections_become_api_errors(self):
        with mock.patch.object(fm, "get_key", return_value="k"), \
                mock.patch.object(fm.urllib.request, "urlopen", side_effect=http.client.RemoteDisconnected("closed")):
            with self.assertRaises(fm.APIError) as cm:
                list(fm.stream_chat("nvidia", {}))
            self.assertEqual(cm.exception.status, 0)
            with self.assertRaises(fm.APIError):
                fm.list_models("nvidia")

        class Cut(FakeResponse):
            def __iter__(self):
                yield b'data: {"choices":[{"delta":{"content":"Hel"}}]}'
                raise http.client.IncompleteRead(b"")

        with mock.patch.object(fm, "_request", return_value=Cut([])), self.assertRaises(fm.APIError):
            list(fm.stream_chat("nvidia", {}))

    def test_empty_and_truncated_answers_are_reported(self):
        def only_reasoning(pv, body):
            yield "delta", {"reasoning": "hmm"}
            yield "finish", "length"

        answer, tried, err = self._query(only_reasoning, {"google": ["gemini-4", "gemini-3"]})
        self.assertIsNone(answer)
        self.assertEqual(len(tried), 1)  # another model would spend the same budget
        self.assertIn("--max-tokens", err)

        def cut(pv, body):
            yield "delta", {"content": "half an ans"}
            yield "finish", "length"

        answer, _, err = self._query(cut, {"google": ["gemini-4"]})
        self.assertEqual(answer, "half an ans")
        self.assertIn("--max-tokens", err)

        def silent(pv, body):
            if body["model"] == "gemini-3":
                yield "delta", {"content": "ok"}

        answer, tried, _ = self._query(silent, {"google": ["gemini-4", "gemini-3"]})
        self.assertEqual((answer, tried[-1]), ("ok", "google/gemini-3"))

    def test_finish_reason_is_reported(self):
        lines = ['data: {"choices":[{"delta":{"content":"a"},"finish_reason":"length"}]}', "data: [DONE]"]
        with mock.patch.object(fm, "_request", return_value=FakeResponse(lines)):
            self.assertEqual(list(fm.stream_chat("nvidia", {})), [("delta", {"content": "a"}), ("finish", "length")])

    def test_bench_keeps_zero_quota_models_hidden(self):
        def stream(pv, body, timeout=300):
            raise fm.APIError(429, "Quota exceeded, limit: 0")
            yield  # pragma: no cover

        with mock.patch.object(fm, "stream_chat", stream):
            result = fm.bench_one("google", "gemini-4-carbon")
        self.assertTrue(fm.is_unavailable(result))

    def test_table_gives_the_real_reason(self):
        bench = {f"google/{m}": {"err": e, "t": time.time()}
                 for m, e in (("gemini-4", "NoQuotaError"), ("gemini-3", "NotFoundError"))}
        with mock.patch.object(fm, "meta_index", return_value={}), mock.patch.object(fm, "load_bench", return_value=bench), \
                mock.patch.object(fm, "catalog", return_value=["gemini-4", "gemini-3"]), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            fm.print_info(["google"], None)
        rows = [r for r in out.getvalue().splitlines() if "UNAVAILABLE" in r]
        self.assertIn("no free quota", rows[0])
        self.assertIn("404", rows[1])


class ProviderList(unittest.TestCase):
    def test_priority_order(self):
        self.assertEqual(list(fm.PROVIDERS), ["nvidia", "openrouter", "groq", "google", "sambanova", "mistral", "apinex"])

    def test_mistral_is_a_plain_openai_compatible_provider(self):
        cfg = fm.PROVIDERS["mistral"]
        self.assertEqual(cfg["base"], "https://api.mistral.ai/v1")
        self.assertEqual(cfg["key"], "MISTRAL_API_KEY")
        self.assertEqual(cfg["url"], "https://console.mistral.ai/api-keys")
        self.assertNotIn("free_suffix", cfg)
        self.assertNotIn("strip", cfg)
        ids = ["mistral-large-latest", "mistral-small-latest"]
        self.assertEqual(fm._filter(ids, cfg, paid=False), ids)

    def test_mistral_note_warns_about_training(self):
        self.assertIn("train", fm.PROVIDERS["mistral"]["note"])

    def test_mistral_key_file(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(fm, "KEY_DIR", Path(d)), \
                mock.patch.dict("os.environ", {}, clear=True):
            (Path(d) / "mistral.env").write_text("MISTRAL_API_KEY=abc\n")
            self.assertEqual(fm.get_key("mistral"), "abc")
            self.assertEqual(fm.active(), ["mistral"])


class ExplicitProvider(unittest.TestCase):
    """APInex: usable, but only when named, and always with its risk notice."""

    def _main(self, *argv, catalogs=None):
        """Run the CLI with keys for nvidia and apinex; returns (stdout, stderr or exit message, requests)."""
        catalogs = catalogs or {"nvidia": ["moonshotai/kimi-k2"], "apinex": ["free/kimi-k9", "kimi-k9-paid"]}
        calls = []

        def stream(pv, body, timeout=300):
            calls.append((pv, body["model"]))
            if pv == "nvidia":
                raise fm.APIError(503, "busy")
            yield "delta", {"content": "ok"}

        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(fm, "KEY_DIR", Path(d)), \
                mock.patch.object(fm, "CACHE_DIR", Path(d) / "cache"), mock.patch.object(fm, "_cautioned", set()), \
                mock.patch.dict("os.environ", {fm.PROVIDERS[p]["key"]: "k" for p in catalogs}, clear=True), \
                mock.patch.object(fm, "list_models", lambda pv: [{"id": i} for i in catalogs.get(pv, [])]), \
                mock.patch.object(fm, "stream_chat", stream), mock.patch.object(fm.time, "sleep"), \
                mock.patch.object(sys, "argv", ["free_models.py", *argv]), \
                mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            try:
                fm.main()
            except SystemExit as e:
                err.write(str(e))
        return out.getvalue(), err.getvalue(), calls

    def test_never_used_on_its_own_even_as_a_fallback(self):
        _, err, calls = self._main("kimi", "hi")
        self.assertEqual({pv for pv, _ in calls}, {"nvidia"})
        self.assertIn("All attempts failed", err)
        self.assertEqual(self._main("kimi", "--resolve")[0].strip(), "nvidia/moonshotai/kimi-k2")
        self.assertNotIn("apinex", self._main("--fav")[0])
        self.assertEqual({pv for pv, _ in self._main("--bench")[2]}, {"nvidia"})

    def test_named_with_p_answers_and_shows_the_caution(self):
        out, err, calls = self._main("kimi", "hi", "-p", "apinex")
        self.assertEqual((out.strip(), calls), ("ok", [("apinex", "free/kimi-k9")]))
        self.assertEqual(err.count("[caution] apinex"), 1)
        self.assertLess(err.index("[caution]"), err.index("[model]"))

    def test_widget_lists_it_marked_as_risky(self):
        page = self._main("--widget")[0]
        self.assertIn('"apinex":"free/kimi-k9"', page)
        self.assertIn('R=["apinex"]', page)
        self.assertIn('F=[["nvidia","moonshotai/kimi-k2"]]', page)  # never offered as a favorite

    def test_tables_show_it_with_the_caution(self):
        out, err, _ = self._main("--info")
        self.assertIn("free/kimi-k9", out)
        self.assertNotIn("kimi-k9-paid", out)
        self.assertIn("[caution] apinex", err)
        self.assertIn("CAUTION", self._main("--providers")[0])

    def test_only_explicit_provider_active(self):
        _, err, calls = self._main("kimi", "hi", catalogs={"apinex": ["free/kimi-k9"]})
        self.assertIn("-p apinex", err)
        self.assertEqual(calls, [])

    def test_firewall_pages_are_summarised(self):
        page = fm.urllib.error.HTTPError("u", 403, "Forbidden", {}, io.BytesIO(b"<!DOCTYPE html><html>blocked"))
        with mock.patch.object(fm, "get_key", return_value="k"), \
                mock.patch.object(fm.urllib.request, "urlopen", side_effect=page), \
                self.assertRaises(fm.APIError) as cm:
            fm.list_models("apinex")
        self.assertNotIn("<", str(cm.exception))
        self.assertIn("firewall", str(cm.exception))


class Keys(unittest.TestCase):
    def test_key_files_and_env(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(fm, "KEY_DIR", Path(d)), \
                mock.patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(fm.get_key("nvidia"))
            (Path(d) / "nvidia.env").write_text("# comment\nexport NVIDIA_API_KEY='abc'\n")
            self.assertEqual(fm.get_key("nvidia"), "abc")
            with mock.patch.dict("os.environ", {"NVIDIA_API_KEY": "env"}):
                self.assertEqual(fm.get_key("nvidia"), "env")
            self.assertEqual(fm.active(), ["nvidia"])


class Cache(unittest.TestCase):
    def test_damaged_cache_is_refetched(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(fm, "CACHE_DIR", Path(d)), \
                mock.patch.object(fm, "list_models", return_value=[{"id": "a/kimi-k3"}]):
            (Path(d) / "nvidia.json").write_text('{"t": 1, "ids": ["a/ki')  # half-written by a parallel run
            self.assertEqual(fm.catalog("nvidia"), ["a/kimi-k3"])
            self.assertEqual(json.loads((Path(d) / "nvidia.json").read_text())["ids"], ["a/kimi-k3"])
            self.assertEqual([p.name for p in Path(d).iterdir()], ["nvidia.json"])  # no temp files left

    def test_bench_keeps_marks_made_while_running(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(fm, "CACHE_DIR", Path(d)), \
                mock.patch.object(fm, "catalog", return_value=["a/glm-5"]), \
                mock.patch("sys.stderr", new_callable=io.StringIO):
            def slow_bench(pv, mid):
                fm.mark_unavailable("openrouter", "b/kimi:free")  # a query running at the same time
                return dict(ttft=1.0, tps=50.0, exact=True, total=2.0, t=1)

            with mock.patch.object(fm, "bench_one", slow_bench):
                fm.run_bench(["nvidia"], None)
            res = fm.load_bench()
            self.assertEqual(res["nvidia/a/glm-5"]["tps"], 50.0)
            self.assertEqual(res["openrouter/b/kimi:free"]["err"], "NotFoundError")


class Favorites(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        patcher = mock.patch.object(fm, "KEY_DIR", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_missing_file_gives_defaults(self):
        self.assertEqual(fm.load_favorites(), ["nemotron ultra", "kimi", "glm"])

    def test_file_is_cleaned(self):
        (self.dir / "favorites").write_text("# x\n\nKimi\nkimi\n glm \nGLM\n", encoding="utf-8")
        self.assertEqual(fm.load_favorites(), ["kimi", "glm"])

    def test_empty_file_means_no_favorites(self):
        (self.dir / "favorites").write_text("", encoding="utf-8")
        self.assertEqual(fm.load_favorites(), [])

    def test_undecodable_file_gives_defaults(self):
        (self.dir / "favorites").write_bytes(b"\xff\xfe\x00")
        self.assertEqual(fm.load_favorites(), fm.DEFAULT_FAVORITES)

    def test_add_and_remove_roundtrip(self):
        (self.dir / "favorites").write_text("kimi\n", encoding="utf-8")
        cats = {"nvidia": NVIDIA}
        self.assertEqual(fm.change_favorite("add", "GLM", cats), ["kimi", "glm"])
        self.assertEqual(fm.load_favorites(), ["kimi", "glm"])
        self.assertEqual(fm.change_favorite("add", "glm", cats), ["kimi", "glm"])  # no-op
        self.assertEqual(fm.change_favorite("remove", "kimi", cats), ["glm"])
        self.assertEqual(fm.change_favorite("remove", "kimi", cats), ["glm"])  # no-op

    def test_add_over_limit_exits_and_keeps_file(self):
        (self.dir / "favorites").write_text("kimi\nglm\ngemma\n", encoding="utf-8")
        with self.assertRaises(SystemExit):
            fm.change_favorite("add", "nemotron", {"nvidia": NVIDIA})
        self.assertEqual((self.dir / "favorites").read_text(encoding="utf-8"), "kimi\nglm\ngemma\n")

    def test_add_unknown_family_exits(self):
        with self.assertRaises(SystemExit):
            fm.change_favorite("add", "nonexistent", {"nvidia": NVIDIA})
        self.assertFalse((self.dir / "favorites").exists())

    def test_add_without_catalogue_skips_validation(self):
        (self.dir / "favorites").write_text("kimi\n", encoding="utf-8")
        self.assertEqual(fm.change_favorite("add", "nonexistent", {}), ["kimi", "nonexistent"])

    def test_remove_works_without_providers(self):
        self.assertEqual(fm.change_favorite("remove", "kimi", {}), ["nemotron ultra", "glm"])

    def test_unknown_action_exits(self):
        with self.assertRaises(SystemExit):
            fm.change_favorite("toggle", "kimi", {})


class Widget(unittest.TestCase):
    CATS = {"nvidia": NVIDIA, "openrouter": OPENROUTER}

    def _build(self, cats=None, favorites=(), bench=None, meta=None, **kw):
        with mock.patch.object(fm, "meta_index", return_value=meta or {}), \
                mock.patch.object(fm, "load_bench", return_value=bench or {}):
            return fm.build_widget(cats or self.CATS, list(favorites), **kw)

    def _data(self, page):
        return json.loads(page.split("const D=", 1)[1].split(";\nconst F=", 1)[0])

    def test_every_chat_model_is_listed(self):
        data = self._data(self._build())
        for pv, ids in self.CATS.items():
            self.assertEqual(sorted(data[pv].split(" ")), sorted(i for i in ids if not fm.NON_CHAT.search(i)))

    def test_details_and_reasons(self):
        meta = {"a/x-1": dict(ctx=1048576, inp=["text", "image"], reasoning=True, open=False)}
        bench = {"nvidia/a/x-2": {"err": "NoQuotaError", "t": time.time()}, "nvidia/a/x-3": {"err": "NotFoundError", "t": time.time()}}
        data = self._data(self._build({"nvidia": ["a/x-1", "a/x-2", "a/x-3", "a/x-4"]}, bench=bench, meta=meta))
        self.assertEqual(data["nvidia"].split(" "), ["a/x-1|1M|vr", "a/x-2||z", "a/x-3||x", "a/x-4"])

    def test_nothing_is_left_to_fill_in_any_language(self):
        self.assertEqual(set(fm.WIDGET_TEXTS["en"]), set(fm.WIDGET_TEXTS["es"]))
        for lang in fm.WIDGET_TEXTS:
            page = self._build(lang=lang)
            self.assertNotRegex(page, r"__[A-Z]+__")
            for key in set(re.findall(r"\bT\.(\w+)", page)):
                self.assertIn(key, fm.WIDGET_TEXTS[lang])

    def test_third_party_names_and_searches_cannot_inject_code(self):
        evil = "</script><script>alert(1)</script>"
        page = self._build({"nvidia": ["a/ok-1", evil, "a b|c"]}, search=evil)
        self.assertEqual(page.count("<script>"), 1)
        self.assertEqual(page.count("</script>"), 1)
        self.assertEqual(self._data(page), {"nvidia": "a/ok-1"})

    def test_favorites_resolve_and_unknown_ones_are_dropped(self):
        with mock.patch.object(fm, "load_favorites", return_value=["kimi", "nonexistent"]):
            self.assertEqual(fm.resolved_favorites(self.CATS), [("kimi", "nvidia", "moonshotai/kimi-k3.1-pro")])


if __name__ == "__main__":
    unittest.main()
