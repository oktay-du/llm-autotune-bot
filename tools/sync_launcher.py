"""Refresh embedded sources, module list and the checkout-only launcher digest."""

import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
launcher = ROOT / "Start.ps1"
text = launcher.read_text("utf8")
blocks = list(re.finditer(r"(?m)^    '([^']+\.py)' = @'\n[\s\S]*?^'@", text))
if not blocks:
    raise SystemExit("Missing embedded source block")
order = [m[1] for m in blocks]
files = sorted((ROOT / "llm_autotune_bot").glob("*.py"), key=lambda f: (order.index(f.name) if f.name in order else len(order), f.name))
sources = {p.name: p.read_text("utf8") for p in files}
if any(re.search(r"(?m)^'@", s) for s in sources.values()):
    raise SystemExit("Source contains a PowerShell here-string terminator")
payload = "\n".join(f"    '{name}' = @'\n{src}\n'@" for name, src in sources.items())
text = text[: blocks[0].start()] + payload + text[blocks[-1].end() :]
stamp = hashlib.sha256("".join(sources.values()).encode()).hexdigest()
text = re.sub(r"(?m)^\$expectedModules = .*", lambda m: "$expectedModules = @(" + ",".join(repr(n) for n in sources) + ")", text)
text = re.sub(r"\$sourceStamp = '\w+'", f"$sourceStamp = '{stamp}'", text)
launcher.write_bytes(text.encode())
readme = ROOT / "README.md"
digest = hashlib.sha256(launcher.read_bytes()).hexdigest().upper()
readme.write_text(
    re.sub(r"(For builds from this checkout, [^\n]*?`)[A-F0-9]{64}", lambda m: m[1] + digest, readme.read_text("utf8")), encoding="utf8"
)
