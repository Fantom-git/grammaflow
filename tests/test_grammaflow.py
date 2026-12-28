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

from ai_engine import GrammarEngine, _extract_json_object, compute_word_diff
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
            save_config(cfg, cfg_path)

            loaded = load_config(cfg_path)
            self.assertEqual(loaded.provider, "gemini")
            self.assertEqual(loaded.debounce_ms, 900)
            self.assertFalse(loaded.auto_expand_card)
            self.assertEqual(loaded.notification_mode, "silent")
            self.assertFalse(loaded.smart_debounce)
            self.assertEqual(loaded.get_api_key("gemini"), "test-key-123")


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


if __name__ == "__main__":
    unittest.main()
