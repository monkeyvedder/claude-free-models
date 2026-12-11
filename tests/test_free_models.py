"""Offline tests for free_models.py (standard library only): python -m unittest discover -s tests -v"""
import importlib.util
import io
import json
import sys
import tempfile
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

    def test_exact_id_and_no_match(self):
        self.assertEqual(fm.best("z-ai/glm-5.3-flash", {"nvidia": NVIDIA}), ("nvidia", "z-ai/glm-5.3-flash"))
        self.assertIsNone(fm.best("does-not-exist", {"nvidia": NVIDIA}))

    def test_ties_go_to_the_first_provider(self):
        cats = {"nvidia": NVIDIA, "openrouter": OPENROUTER}
        self.assertEqual(fm.best("nemotron ultra", cats)[0], "nvidia")
        cats = {"openrouter": OPENROUTER, "nvidia": NVIDIA}
        self.assertEqual(fm.best("nemotron ultra", cats)[0], "openrouter")

    def test_unavailable_models_are_skipped(self):
        bench = {"nvidia/google/gemma-3-12b-it": {"err": "NotFoundError"}}
        with mock.patch.object(fm, "load_bench", return_value=bench), \
                mock.patch.object(fm, "catalog", return_value=NVIDIA):
            self.assertEqual(fm.pick("gemma", ["nvidia"])[1], "google/gemma-3-4b-it")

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
        marked.assert_called_once_with("nvidia", "nvidia/x-1")

    def test_zero_quota_429_marks_unavailable_without_retrying(self):
        calls = []

        def fake_stream(pv, body, timeout=300):
            calls.append(pv)
            raise fm.APIError(429, "Quota exceeded for metric: free_tier_input_token_count, limit: 0, model: x")
            yield  # pragma: no cover

        with mock.patch.object(fm, "stream_chat", fake_stream), mock.patch.object(fm.time, "sleep") as slept, \
                mock.patch.object(fm, "mark_unavailable") as marked, \
                mock.patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(fm.AllUnavailable):
            fm.ask([("google", "gemini-4-carbon")], "hi")
        self.assertEqual(calls, ["google"])
        slept.assert_not_called()
        marked.assert_called_once_with("google", "gemini-4-carbon")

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


class ProviderList(unittest.TestCase):
    def test_priority_order(self):
        self.assertEqual(list(fm.PROVIDERS), ["nvidia", "openrouter", "groq", "google", "sambanova", "mistral"])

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


class Picker(unittest.TestCase):
    CATS = {"nvidia": NVIDIA, "openrouter": OPENROUTER}

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        patcher = mock.patch.object(fm, "KEY_DIR", self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_defaults_resolve_to_favorites(self):
        out = fm.build_picker(self.CATS)
        self.assertEqual([f["query"] for f in out["favorites"]], ["nemotron ultra", "kimi", "glm"])
        kimi = out["favorites"][1]
        self.assertEqual((kimi["provider"], kimi["model"]), ("nvidia", "moonshotai/kimi-k3.1-pro"))

    def test_unresolvable_favorite_is_dropped(self):
        (self.dir / "favorites").write_text("kimi\nnonexistent\n", encoding="utf-8")
        self.assertEqual([f["query"] for f in fm.build_picker(self.CATS)["favorites"]], ["kimi"])

    def test_empty_favorites_file_gives_empty_list(self):
        (self.dir / "favorites").write_text("", encoding="utf-8")
        self.assertEqual(fm.build_picker(self.CATS)["favorites"], [])

    def test_others_exclude_favorites(self):
        families = [o["family"] for o in fm.build_picker(self.CATS)["others"]]
        self.assertNotIn("kimi", families)
        self.assertNotIn("glm", families)
        self.assertNotIn("nemotron", families)  # favorite "nemotron ultra" covers the family
        self.assertIn("gemma", families)
        self.assertNotIn("meta", families)  # not a known family

    def test_nemotron_variants(self):
        (self.dir / "favorites").write_text("kimi\n", encoding="utf-8")
        others = {o["family"]: o for o in fm.build_picker(self.CATS)["others"]}
        queries = [v["query"] for v in others["nemotron"]["variants"]]
        self.assertIn("nemotron ultra", queries)
        self.assertEqual(others["gemma"]["variants"], [])

    def test_output_is_json_with_unicode(self):
        out = fm.build_picker({"nvidia": ["a/kimi-k3", "a/gemma-é-4b"]})
        self.assertEqual(json.loads(json.dumps(out, ensure_ascii=False)), out)


if __name__ == "__main__":
    unittest.main()
