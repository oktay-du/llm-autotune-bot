import io
import unittest

from llm_autotune_bot.menu import MenuState, render, run_menu


class MenuTests(unittest.TestCase):
    def test_human_flow(self):
        models = [
            {"name": "Qwen Small", "role": "text", "tuning_status": "missing", "next_step": "tuning"},
            {"name": "Vision Model", "role": "vision", "tuning_status": "ready", "next_step": "benchmark"},
        ]
        keys = iter(["enter", "/", "q", "w", "enter", "space", "enter", "enter", "enter", "enter"])
        result = run_menu(models, key_reader=lambda: next(keys), output=io.StringIO())
        self.assertEqual(result["action"], "Tuning + Benchmark")
        self.assertEqual(result["models"], ["Qwen Small"])
        self.assertEqual(result["length"], "minimal")

    def test_help_and_back(self):
        state = MenuState([{"name": "A"}])
        state.handle("?")
        self.assertIn("Space", render(state))
        state.handle("x")
        state.handle("enter")
        state.handle("esc")
        self.assertEqual(state.screen, "action")
