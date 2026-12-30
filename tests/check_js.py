#!/usr/bin/env python3
"""Syntax-check every inline <script> in index.html with node --check.

Run:  python3 tests/check_js.py   (requires node in PATH)
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "index.html").read_text(encoding="utf-8")

scripts = [m.group(1) for m in re.finditer(r"<script[^>]*>(.*?)</script>", HTML, re.S)]
if not scripts:
    print("No inline scripts found — something is wrong.")
    sys.exit(1)

failed = 0
for i, body in enumerate(scripts):
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(body)
        path = f.name
    result = subprocess.run(["node", "--check", path], capture_output=True, text=True)
    Path(path).unlink(missing_ok=True)
    status = "ok" if result.returncode == 0 else "FAIL"
    print(f"script {i}: {status} ({len(body)} chars)")
    if result.returncode != 0:
        failed += 1
        print(result.stderr)

sys.exit(1 if failed else 0)
