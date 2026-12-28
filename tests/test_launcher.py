import re
from hashlib import sha256
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]


def normalized(path):
    return path.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")


class LauncherTests(TestCase):
    def test_embedded_sources_match_package(self):
        launcher = normalized(ROOT / "Start.ps1")
        embedded = {
            name: body[:-1]
            for name, body in re.findall(
                r"^    '([^']+\.py)' = @'\n(.*?)^'@", launcher, re.M | re.S
            )
        }
        package = {
            path.name: normalized(path)
            for path in (ROOT / "llm_autotune_bot").glob("*.py")
        }
        stamp = sha256("".join(embedded.values()).encode()).hexdigest()
        self.assertIn(f"$sourceStamp = '{stamp}'", launcher)
        self.assertEqual(embedded, package)

    def test_version_and_readme_hash_are_synchronized(self):
        launcher_bytes = (ROOT / "Start.ps1").read_bytes()
        launcher = launcher_bytes.decode("utf-8-sig")
        version = re.search(r"^\$version = '([^']+)'", launcher, re.M).group(1)
        self.assertIn(f"# LLM Autotune Bot {version} |", launcher)
        self.assertIn(
            f'__version__ = "{version}"',
            normalized(ROOT / "llm_autotune_bot" / "__init__.py"),
        )
        self.assertIn(f'version = "{version}"', normalized(ROOT / "pyproject.toml"))
        readme = normalized(ROOT / "README.md")
        self.assertIn(f"Download Start.ps1 · {version}", readme)
        self.assertIn(sha256(launcher_bytes).hexdigest().upper(), readme)

    def test_gitignore_keeps_deny_by_default_whitelist_current(self):
        lines = normalized(ROOT / ".gitignore").splitlines()
        self.assertEqual(lines[0], "*")
        required = {
            "!/.gitattributes",
            "!/.github/dependabot.yml",
            "!/.github/workflows/*.yml",
            "!/llm_autotune_bot/*.py",
            "!/tests/*.py",
            "!/images/*.png",
            "!/images/*.gif",
            "!/SECURITY.md",
            "!/Start.ps1",
        }
        self.assertTrue(required.issubset(lines))
