"""lib's Python runs as `python3 -I -S`: no installed package, so whatever of sala_web it imports must need none."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
IMPORTED = sorted({name.strip().split(" as ")[0]
                   for script in (REPO / "lib").glob("*.py")
                   for line in re.findall(r"^\s*from sala_web import ([^#\n]+)", script.read_text(), re.M)
                   for name in line.split(",")})


@pytest.mark.parametrize("module", IMPORTED)
def test_it_imports_without_installed_packages(module):
    code = f"import sys; sys.path.insert(0, sys.argv[1]); from sala_web import {module}"
    r = subprocess.run([sys.executable, "-I", "-S", "-c", code, str(REPO / "web" / "src")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
