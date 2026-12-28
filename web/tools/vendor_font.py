"""Write static/fonts/pretendard/ from the Pretendard release on npm (SIL OFL 1.1), checked against the release's published hash.

    uv run python tools/vendor_font.py

The files are the release's variable dynamic subset, byte for byte, and its license. The one change is in the style sheet: each
file's address carries that file's version (pageversion.py), so a browser keeps it without re-checking."""

from __future__ import annotations

import base64
import hashlib
import io
import re
import shutil
import tarfile
import urllib.request
from pathlib import Path

VERSION = "1.3.9"
URL = f"https://registry.npmjs.org/pretendard/-/pretendard-{VERSION}.tgz"
INTEGRITY = "PaQAADyLY5v4kYFwkpSJHbSSYIkiriY/1xXw75TKoZ9UQQqeU+tvP05yTdZAWibiIYoo8ZKtRv8PM7w0IaywSw=="   # sha512, base64
OUT = Path(__file__).resolve().parents[1] / "src/sala_web/static/fonts/pretendard"
BASE = "package/dist/web/variable/"
SHEET = BASE + "pretendardvariable-dynamic-subset.css"


def main() -> None:
    with urllib.request.urlopen(URL, timeout=120) as r:
        blob = r.read()
    got = base64.b64encode(hashlib.sha512(blob).digest()).decode()
    if got != INTEGRITY:
        raise SystemExit(f"{URL}: sha512 {got} is not the pinned one")
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        def read(name: str) -> bytes:
            return tar.extractfile(name).read()

        shutil.rmtree(OUT, ignore_errors=True)
        OUT.mkdir(parents=True)
        (OUT / "LICENSE.txt").write_bytes(read("package/dist/LICENSE.txt"))

        def vendored(match: re.Match) -> str:
            name = match[1]
            data = read(BASE + "woff2-dynamic-subset/" + name)
            (OUT / name).write_bytes(data)
            return f"url({name}?v={hashlib.sha256(data).hexdigest()[:12]})"

        css = re.sub(r"url\(\./woff2-dynamic-subset/([\w.]+\.woff2)\)", vendored, read(SHEET).decode())
        (OUT / "pretendard.css").write_text(css)


if __name__ == "__main__":
    main()
