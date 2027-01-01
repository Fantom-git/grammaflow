"""Automated unit and integration tests for GrammaFlow."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ai_engine import (
    GrammarEngine,
    _extract_json_object,
    checked_http_url,
    compute_word_diff,
    describe_opencode_access_error,
    discover_provider_models,
    is_opencode_endpoint,
    parse_discovered_models,
    resolve_model_list_url,
    resolve_openai_chat_url,
    resolve_openai_endpoint,
    validate_custom_headers,
)
from config import AppConfig, load_config, save_config
from text_utils import (
    compute_adaptive_debounce_ms,
    detect_number_changes,
    has_thai_script,
    meets_min_length,
    should_skip_auto_check,
)
from win32_bridge import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, VK_RETURN, parse_hotkey_string


class TestConfig(unittest.TestCase):
    def test_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            cfg = AppConfig(
                provider="gemini",
                debounce_ms=900,
                auto_expand_card=False,
                notification_mode="silent",
                smart_debounce=False,
            )
            cfg.api_keys["gemini"] = "test-key-123"
            cfg.custom_headers["custom"] = {"X-Workspace": "ws-1"}
            save_config(cfg, cfg_path)

            loaded = load_config(cfg_path)
            self.assertEqual(loaded.provider, "gemini")
            self.assertEqual(loaded.debounce_ms, 900)
            self.assertFalse(loaded.auto_expand_card)
            self.assertEqual(loaded.notification_mode, "silent")
            self.assertFalse(loaded.smart_debounce)
            self.assertEqual(loaded.get_api_key("gemini"), "test-key-123")
            self.assertEqual(loaded.get_custom_headers("custom"), {"X-Workspace": "ws-1"})


class TestPackASmartDebounceAndHotkeys(unittest.TestCase):
    def test_smart_debounce_adapts_to_sentence_state(self) -> None:
        # Completed sentence -> faster than base
        d_done = compute_adaptive_debounce_ms("He went to school yesterday.", 1200, True)
        self.assertIsNotNone(d_done)
        self.assertLess(d_done, 900)

        # Abbreviation like Dr. or decimal 3.14 -> NOT treated as sentence end
        d_abbrev = compute_adaptive_debounce_ms("I met Dr.", 1200, True)
        self.assertIsNotNone(d_abbrev)
        self.assertGreaterEqual(d_abbrev, 1200)

        d_dec = compute_adaptive_debounce_ms("The p value is 0.05", 1200, True)
        self.assertIsNotNone(d_dec)
        self.assertGreaterEqual(d_dec, 1200)

        # Trailing conjunction -> waits longer
        d_conj = compute_adaptive_debounce_ms("He stayed home because", 1200, True)
        self.assertIsNotNone(d_conj)
        self.assertGreater(d_conj, 1800)

        # URLs, emails, and pure numbers -> skipped
        self.assertIsNone(compute_adaptive_debounce_ms("https://example.com/test", 1200, True))
        self.assertIsNone(compute_adaptive_debounce_ms("doctor@msu.ac.th", 1200, True))
        self.assertTrue(should_skip_auto_check("12345.67"))

    def test_parse_hotkey_string(self) -> None:
        mods, vk = parse_hotkey_string("Ctrl+Alt+Enter", 0, 0)
        self.assertEqual(mods, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT)
        self.assertEqual(vk, VK_RETURN)

        mods2, vk2 = parse_hotkey_string("Ctrl+Shift+G", 0, 0)
        self.assertEqual(mods2, MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT)
        self.assertEqual(vk2, ord("G"))


class TestWordDiffAndJson(unittest.TestCase):
    def test_word_diff_detects_replacement(self) -> None:
        spans = compute_word_diff("He go to school.", "He went to school.")
        ops = [(op, txt.strip()) for op, txt in spans if txt.strip()]
        self.assertIn(("delete", "go"), ops)
        self.assertIn(("insert", "went"), ops)

    def test_extract_json_strips_markdown_fences(self) -> None:
        raw = '```json\n{"has_issues": true, "corrected": "Hello world.", "summary": "Fixed"}\n```'
        parsed = _extract_json_object(raw)
        self.assertTrue(parsed["has_issues"])
        self.assertEqual(parsed["corrected"], "Hello world.")


class TestGrammarEngineProviders(unittest.TestCase):
    def test_languagetool_applies_multiple_fixes_right_to_left(self) -> None:
        engine = GrammarEngine()
        cfg = AppConfig(provider="languagetool")

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "matches": [
                {
                    "offset": 4,
                    "length": 4,
                    "shortMessage": "Spelling",
                    "replacements": [{"value": "don't"}],
                },
                {
                    "offset": 19,
                    "length": 3,
                    "shortMessage": "Agreement",
                    "replacements": [{"value": "were"}],
                },
            ]
        }

        with patch.object(engine._session, "post", return_value=mock_resp):
            res = engine.check("She dont know they was late.", cfg, mode="fix")

        self.assertTrue(res.has_issues)
        self.assertEqual(res.corrected, "She don't know they were late.")
        self.assertEqual(res.error, "")

        # Verify LRU cache hit on second identical request
        res2 = engine.check("She dont know they was late.", cfg, mode="fix")
        self.assertTrue(res2.cached)
        self.assertEqual(engine.stats.cache_hits, 1)

    def test_gemini_provider_parses_json_and_tokens(self) -> None:
        engine = GrammarEngine()
        cfg = AppConfig(provider="gemini")
        cfg.api_keys["gemini"] = "fake-gemini-key"

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "has_issues": True,
                                        "corrected": "He went to school yesterday.",
                                        "summary": "Fixed past tense verb.",
                                    }
                                )
                            }
                        ]
                    }
                }
            ],
            "usageMetadata": {"totalTokenCount": 42},
        }

        with patch.object(engine._session, "post", return_value=mock_resp):
            res = engine.check("He go to school yesterday.", cfg, mode="fix")

        self.assertTrue(res.has_issues)
        self.assertEqual(res.corrected, "He went to school yesterday.")
        self.assertEqual(res.tokens_used, 42)
        self.assertEqual(engine.stats.total_tokens, 42)

    def test_deepseek_provider_parses_json_and_tokens(self) -> None:
        engine = GrammarEngine()
        cfg = AppConfig(provider="deepseek")
        cfg.api_keys["deepseek"] = "fake-deepseek-key"

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "has_issues": True,
                                "corrected": "He is bad, and it did not work.",
                                "summary": "Fixed verb agreement and tense.",
                            }
                        )
                    }
                }
            ],
            "usage": {"total_tokens": 58},
        }

        with patch.object(engine._session, "post", return_value=mock_resp) as mock_post:
            res = engine.check("He are bad and it were not worked.", cfg, mode="fix")

        self.assertTrue(res.has_issues)
        self.assertEqual(res.corrected, "He is bad, and it did not work.")
        self.assertEqual(res.tokens_used, 58)
        self.assertIn("api.deepseek.com", mock_post.call_args.args[0])

    def test_ollama_provider_parses_response(self) -> None:
        engine = GrammarEngine()
        cfg = AppConfig(provider="ollama")

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "message": {
                "content": json.dumps(
                    {
                        "has_issues": True,
                        "corrected": "Please let me know at your earliest convenience.",
                        "summary": "Made phrasing more formal.",
                    }
                )
            },
            "prompt_eval_count": 30,
            "eval_count": 15,
        }

        with patch.object(engine._session, "post", return_value=mock_resp) as mock_post:
            res = engine.check("tell me asap", cfg, mode="formal")

        self.assertTrue(res.has_issues)
        self.assertEqual(res.tokens_used, 45)
        self.assertIn("earliest convenience", res.corrected)
        sent_payload = mock_post.call_args.kwargs["json"]
        self.assertEqual(sent_payload["keep_alive"], "30m")
        self.assertEqual(sent_payload["options"]["num_ctx"], 1024)
        self.assertEqual(sent_payload["options"]["temperature"], 0.0)

    def test_number_safety_guard_and_glossary_injection(self) -> None:
        engine = GrammarEngine()
        cfg = AppConfig(provider="deepseek", protected_terms=["HbA1c", "SGLT2i"])
        cfg.api_keys["deepseek"] = "fake-key"

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "has_issues": True,
                                "corrected": "Patients on SGLT2i showed 0.5 mg reduction in HbA1c.",
                                "summary": "Improved phrasing.",
                            }
                        )
                    }
                }
            ],
            "usage": {"total_tokens": 40},
        }

        with patch.object(engine._session, "post", return_value=mock_resp) as mock_post:
            res = engine.check("Patient on SGLT2i show 0.05 mg reduction in HbA1c.", cfg, mode="academic")

        self.assertIn("0.05 mg", res.warning)
        self.assertIn("0.5 mg", res.warning)
        prompt_sent = mock_post.call_args.kwargs["json"]["messages"][1]["content"]
        self.assertIn("HbA1c", prompt_sent)
        self.assertIn("SGLT2i", prompt_sent)


class TestResearchUpgrades(unittest.TestCase):
    def test_thai_script_detection_and_length(self) -> None:
        thai = "จากผลการศึกษาพบว่าผู้ป่วยมีอาการดีขึ้น"
        self.assertTrue(has_thai_script(thai))
        self.assertTrue(meets_min_length(thai, min_words=3))
        self.assertFalse(meets_min_length("สวัสดี", min_words=3))

    def test_number_change_detector(self) -> None:
        self.assertEqual(detect_number_changes("Give 10 mg daily.", "Administer 10 mg daily."), [])
        mismatches = detect_number_changes("Dose is 0.05 mg (p < 0.01).", "Dose is 0.5 mg (p < 0.01).")
        self.assertEqual(mismatches, [("0.05 mg", "0.5 mg")])


class TestCustomEndpointNormalization(unittest.TestCase):
    def test_resolve_openai_chat_url(self) -> None:
        self.assertEqual(
            resolve_openai_chat_url("https://opencode.ai/inference/go/openai/v1/"),
            "https://opencode.ai/inference/go/openai/v1/chat/completions",
        )
        self.assertEqual(
            resolve_openai_chat_url("https://opencode.ai/inference/go/openai/v1"),
            "https://opencode.ai/inference/go/openai/v1/chat/completions",
        )
        self.assertEqual(
            resolve_openai_chat_url("https://api.deepseek.com/v1/chat/completions"),
            "https://api.deepseek.com/v1/chat/completions",
        )
        self.assertEqual(
            resolve_openai_chat_url("https://example.com"),
            "https://example.com/v1/chat/completions",
        )
        self.assertEqual(
            resolve_openai_chat_url("https://example.com/v1/?foo=bar"),
            "https://example.com/v1/chat/completions?foo=bar",
        )

    def test_custom_opencode_url_appends_path_and_session_header(self) -> None:
        engine = GrammarEngine()
        cfg = AppConfig(provider="custom")
        cfg.api_keys["custom"] = "fake-opencode-key"
        cfg.models["custom"] = "deepseek-v4.1-flash"
        cfg.base_urls["custom"] = "https://opencode.ai/inference/go/openai/v1/"

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "has_issues": True,
                                "corrected": "He went to school yesterday.",
                                "summary": "Fixed verb tense.",
                            }
                        )
                    }
                }
            ],
            "usage": {"total_tokens": 30},
        }

        with patch.object(engine._session, "post", return_value=mock_resp) as mock_post:
            res = engine.check("He go to school yesterday.", cfg, mode="fix")

        self.assertEqual(res.error, "")
        self.assertEqual(res.corrected, "He went to school yesterday.")
        called_url = mock_post.call_args.args[0]
        called_headers = mock_post.call_args.kwargs["headers"]
        self.assertEqual(called_url, "https://opencode.ai/inference/go/openai/v1/chat/completions")
        self.assertRegex(called_headers["x-opencode-session"], r"^[a-f0-9]{64}$")
        self.assertTrue(called_headers["User-Agent"].startswith("GrammaFlow/"))

    def test_opencode_go_provider_uses_session_header_without_response_format(self) -> None:
        engine = GrammarEngine()
        cfg = AppConfig(provider="opencode_go")
        cfg.api_keys["opencode_go"] = "fake-opencode-key"

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "has_issues": False,
                                "corrected": "Hello world.",
                                "summary": "Looks good.",
                            }
                        )
                    }
                }
            ],
            "usage": {"total_tokens": 20},
        }

        with patch.object(engine._session, "post", return_value=mock_resp) as mock_post:
            res = engine.check("Hello world.", cfg, mode="fix")

        self.assertEqual(res.error, "")
        self.assertEqual(
            mock_post.call_args.args[0],
            "https://opencode.ai/inference/go/openai/v1/chat/completions",
        )
        self.assertIn("x-opencode-session", mock_post.call_args.kwargs["headers"])
        self.assertNotIn("response_format", mock_post.call_args.kwargs["json"])

    def test_checked_url_and_endpoint_resolution_match_agy_kit(self) -> None:
        self.assertEqual(checked_http_url("https://example.com/v1#frag").fragment, "")
        with self.assertRaises(ValueError):
            checked_http_url("ftp://example.com/v1")
        with self.assertRaises(ValueError):
            checked_http_url("https://user:pass@example.com/v1")

        self.assertEqual(
            resolve_openai_endpoint("https://x.test/compatible-mode/v1/responses", "chat/completions"),
            "https://x.test/compatible-mode/v1/chat/completions",
        )
        self.assertEqual(
            resolve_openai_endpoint("https://x.test/openai", "chat/completions"),
            "https://x.test/openai/v1/chat/completions",
        )
        self.assertEqual(
            resolve_openai_endpoint("https://x.test/v1/chat/completions", "models"),
            "https://x.test/v1/models",
        )
        self.assertEqual(
            resolve_model_list_url("https://opencode.ai/inference/go/openai/v1/", "custom"),
            "https://opencode.ai/inference/go/v1/models",
        )
        self.assertEqual(
            resolve_model_list_url("https://opencode.ai/zen/v1/chat/completions", "custom"),
            "https://opencode.ai/zen/v1/models",
        )

    def test_is_opencode_endpoint_strict_origin(self) -> None:
        self.assertTrue(is_opencode_endpoint("https://opencode.ai/inference/go/openai/v1/", "custom"))
        self.assertTrue(is_opencode_endpoint("https://gateway.example/v1/chat/completions", "opencode_go"))
        self.assertFalse(is_opencode_endpoint("https://opencode.ai.example/inference/v1/", "custom"))
        self.assertFalse(is_opencode_endpoint("https://evil.example/opencode.ai/v1/", "custom"))
        self.assertFalse(is_opencode_endpoint("http://opencode.ai/inference/v1/", "custom"))

    def test_parse_models_and_discover_provider_models(self) -> None:
        parsed = parse_discovered_models(
            {
                "data": [
                    {"id": "deepseek-v4.1-flash", "type": "chat"},
                    {"id": "text-embedding-3-small", "type": "embedding"},
                    {"id": "hy4-flash", "architecture": {"output_modalities": ["text"]}},
                    {"id": "img-gen", "architecture": {"output_modalities": ["image"]}},
                    {"id": "deepseek-v4.1-flash"},
                ]
            }
        )
        self.assertEqual(parsed, ["deepseek-v4.1-flash", "hy4-flash"])

        cfg = AppConfig(provider="opencode_go")
        cfg.api_keys["opencode_go"] = "secret-key"
        cfg.custom_headers["opencode_go"] = {"X-Tenant": "t1"}
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": [{"id": "deepseek-v4.1-flash"}, {"id": "hy4-flash"}]}
        with patch("ai_engine.requests.get", return_value=mock_resp) as mock_get:
            models = discover_provider_models(cfg, "opencode_go")
        self.assertEqual(models, ["deepseek-v4.1-flash", "hy4-flash"])
        self.assertEqual(mock_get.call_args.args[0], "https://opencode.ai/inference/go/v1/models")
        self.assertEqual(mock_get.call_args.kwargs["headers"]["Authorization"], "Bearer secret-key")
        self.assertEqual(mock_get.call_args.kwargs["headers"]["X-Tenant"], "t1")
        self.assertTrue(mock_get.call_args.kwargs["headers"]["User-Agent"].startswith("GrammaFlow/"))
        self.assertFalse(mock_get.call_args.kwargs["allow_redirects"])

    def test_custom_header_validation_and_opencode_error_classification(self) -> None:
        self.assertEqual(validate_custom_headers({"X-Workspace": "w1"}), {"X-Workspace": "w1"})
        for bad in ({"Host": "evil"}, {"Content-Length": "10"}, {"X-Bad": "a\nb"}):
            with self.assertRaises(ValueError):
                validate_custom_headers(bad)
        self.assertIn("401", describe_opencode_access_error(401, "leak-secret"))
        self.assertNotIn("leak-secret", describe_opencode_access_error(401, "leak-secret"))
        self.assertIn("403", describe_opencode_access_error(403, "free tier can only be used from within opencode"))


class TestBrandIconGenerator(unittest.TestCase):
    def test_brand_icon_renders_active_and_paused_variants(self) -> None:
        from make_icon import generate_app_icon, generate_tray_icon, render_brand_glyph, render_brand_icon

        active = render_brand_icon(64, active=True)
        paused = render_brand_icon(64, active=False)
        dark = render_brand_icon(64, active=True, variant="dark")
        tinted = render_brand_icon(64, active=True, variant="tinted")
        glyph = render_brand_glyph(32, color=(10, 132, 255))

        for img, expected_size in ((active, (64, 64)), (paused, (64, 64)), (dark, (64, 64)), (tinted, (64, 64)), (glyph, (32, 32))):
            self.assertEqual(img.size, expected_size)
            self.assertEqual(img.mode, "RGBA")
            # Corners stay transparent on squircle and glyph outputs
            self.assertEqual(img.getpixel((0, 0))[3], 0)

        # Center contains opaque hero sparkle
        self.assertGreater(active.getpixel((30, 34))[3], 240)
        # Companion micro-sparkle occupies the upper-right negative space
        comp_px = active.getpixel((46, 18))
        badge_px = active.getpixel((12, 32))
        self.assertGreater(comp_px[0], badge_px[0] + 40)
        # Small <= 18 px icon uses clean centered single star
        tiny = render_brand_icon(16, active=True)
        self.assertEqual(tiny.size, (16, 16))
        self.assertGreater(tiny.getpixel((8, 8))[0], 200)
        # Active blue differs from paused gray and dark variant
        self.assertNotEqual(active.getpixel((12, 32)), paused.getpixel((12, 32)))
        self.assertNotEqual(active.getpixel((12, 32)), dark.getpixel((12, 32)))

        with tempfile.TemporaryDirectory() as td:
            app_ico = generate_app_icon(Path(td) / "grammaflow.ico")
            tray_ico = generate_tray_icon(Path(td) / "tray.ico", active=True)
            self.assertTrue(app_ico.exists() and app_ico.stat().st_size > 1000)
            self.assertTrue(tray_ico.exists() and tray_ico.stat().st_size > 500)


if __name__ == "__main__":
    unittest.main()
