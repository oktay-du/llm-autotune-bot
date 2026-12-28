import os
import tempfile
import unittest
from unittest.mock import patch

from llm_autotune_bot.control import build


class MatrixPreference(unittest.TestCase):
    def test_persistent_local_preference(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LLM_LAB_HOME=tmp, LLM_ALLOW=""):
            api = build()
            read, write = "appearance.matrix", "appearance.matrix-set"
            self.assertTrue(api.call(read, {})["enabled"])
            for args in ({"enabled": False}, {"enabled": "no", "confirm": True}):
                with self.assertRaises(ValueError):
                    api.call(write, args)
            with self.assertRaises(ValueError):
                api.call(write, {"enabled": False, "confirm": True}, True)
            for value in (False, True):
                api.call(write, {"enabled": value, "confirm": True})
                self.assertIs(build().call(read, {})["enabled"], value)
