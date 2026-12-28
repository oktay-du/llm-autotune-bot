import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_autotune_bot import desktop_update as u
from llm_autotune_bot.control import build


class LocalUpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        local = patch.dict(os.environ, LOCALAPPDATA=temp.name, LLM_ALLOW="")
        local.start()
        self.addCleanup(local.stop)
        self.api = build()

    def test_contract(self):
        self.assertEqual(self.api.call("app.update.status", {})["version"], u.VERSION)
        with patch.object(u, "fetch", side_effect=TimeoutError):
            with self.assertRaisesRegex(ValueError, "GitHub"):
                self.api.call("app.update.check", {})
        for confirmed in (False, True):
            with self.assertRaises(ValueError):
                self.api.call("app.update.install", dict(confirmed=confirmed, target="v2", review_id="x"), remote=True)
        with self.assertRaises(ValueError):
            self.api.call("app.update.check", dict(path="x.exe"))

    def test_online(self):
        release = dict(tag_name="v0.1.0", prerelease=False, draft=False, assets=[])

        def check():
            with patch.object(u, "fetch", return_value=io.BytesIO(json.dumps(release).encode())):
                return self.api.call("app.update.check", {})

        self.assertEqual(check()["state"], "current")
        release["tag_name"] = "v99.0.0"
        self.assertEqual(check()["state"], "unavailable")
        asset = dict(
            id=1, name=f"{u.APP}-99.0.0-Matrix-Updater-1.4.1-win-x64.exe", state="uploaded", size=1234, digest="sha256:" + "a" * 64
        )
        release["assets"] = [asset]
        self.assertTrue(check()["available"])
        legacy = asset.copy()
        filename = "llm-autotune-bot-99.0.0-x64.exe"
        for wrong in (
            filename.replace("99.0.0", "98.0.0"),
            filename.replace("x64", "arm64"),
            "other-app-99.0.0-x64.exe",
            filename + ".bak",
        ):
            with self.subTest(name=wrong):
                asset["name"] = wrong
                self.assertEqual(check()["state"], "unavailable")
        asset["name"] = filename
        release["assets"] = [asset, legacy]
        self.assertEqual(check()["state"], "unavailable")
        release["assets"] = [asset]
        info = check()
        self.assertEqual(info["asset"], filename)
        self.assertTrue(info["available"])
        asset["id"] = 2
        with patch.object(u, "latest", return_value=check()), patch.object(u, "download") as download:
            with self.assertRaisesRegex(ValueError, "Offer changed"):
                self.api.call("app.update.install", dict(confirmed=True, target=info["target"], review_id=info["review_id"]))
            download.assert_not_called()
        with patch.object(u, "fetch", return_value=io.BytesIO(b"X" * 1234)), self.assertRaises(ValueError):
            u.download(info)
        self.assertFalse(list(self.root.rglob("*.part")))
        release["assets"].append(asset)
        self.assertEqual(check()["state"], "unavailable")
        release["prerelease"] = True
        with self.assertRaises(ValueError):
            check()

    def test_signature(self):
        import hashlib

        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        except ImportError:
            self.skipTest("Optional source checkout dependency")
        key = Ed25519PrivateKey.generate()
        with patch.object(u, "PUBLIC", key.public_key().public_bytes_raw().hex()):

            def package(app=u.APP, version=u.VERSION):
                meta = (
                    json.dumps(dict(format="AV-WIN64-1", app=app, version=version, sha256=hashlib.sha256(b"TEST").hexdigest()))
                    .encode()
                    .ljust(256)
                )
                return b"TEST" + meta + key.sign(meta)

            good = package()
            for bad in [package("other"), package(version="0.0.1"), good[:-1], b"BAD!" + good[4:], b""]:
                with self.assertRaises(ValueError):
                    u.verify(io.BytesIO(bad))
            self.assertEqual(u.verify(io.BytesIO(good))[0], u.VERSION)
