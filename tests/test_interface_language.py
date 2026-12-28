"""Offline desktop language and transport contract."""

import os
import tempfile
import unittest
from pathlib import Path
from string import Formatter
from unittest.mock import patch

from llm_autotune_bot import control as agent
from llm_autotune_bot import desktop_update, ui_language


class LanguageTest(unittest.TestCase):
    def test_language_and_update_status(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, LOCALAPPDATA=folder, LLM_LAB_HOME=folder):
            api = agent.build()
            self.assertEqual(ui_language.language(), "en")
            api.call("appearance.matrix-set", {"enabled": False, "confirm": True})
            for code, title in zip(ui_language.LANGUAGES, ["Settings", "Einstellungen", "Ayarlar", "الإعدادات"], strict=True):
                with self.subTest(language=code):
                    request = {"language": code, "confirm": True}
                    api.call("appearance.language-set", request)
                    self.assertEqual(api.call("appearance.language", {})["language"], code)
                    self.assertEqual(ui_language.t("Settings"), title)
                    self.assertIn(desktop_update.VERSION, desktop_update.update("status")["message"])
                    self.assertFalse(api.call("appearance.matrix", {})["enabled"])
                    with patch.object(desktop_update, "fetch", side_effect=TimeoutError):
                        with self.assertRaisesRegex(ValueError, "GitHub"):
                            desktop_update.update("check")
            for args in ({"language": "ar"}, {"language": "other", "confirm": True}):
                with self.assertRaises(ValueError):
                    api.call("appearance.language-set", args)
            ui_language.path().write_text("bad", encoding="utf8")
            self.assertEqual(ui_language.language(), "en")
            self.assertTrue(ui_language.path().is_relative_to(Path(folder).resolve()))

    def test_placeholders(self):
        def fields(s):
            return sorted((k, fmt) for _, k, fmt, _ in Formatter().parse(s) if k is not None)

        for english, values in ui_language.MESSAGES.items():
            self.assertEqual(len(values), 3)
            for text in values:
                self.assertTrue(text.strip())
                self.assertEqual(fields(english), fields(text), english)
