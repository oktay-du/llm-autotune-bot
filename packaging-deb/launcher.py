#!/usr/bin/python3 -I
"""Use the installed payload. No elevated setup or system service at first launch."""
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
os.umask(0o077)
args = sys.argv[1:] or ["commands"]
data = Path(__file__).resolve().parents[1]/"lib"/"llm-autotune-bot"

import runpy

sys.path.insert(0,str(data))
sys.argv=[sys.argv[0],*args]
runpy.run_module("llm_autotune_bot", run_name="__main__",alter_sys=True)
