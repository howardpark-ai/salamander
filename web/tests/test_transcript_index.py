"""The lookups of one line by its uuid (find_image, find_sent_file, find_md_image) read a transcript once, not from its
first byte on every request: how many bytes they read, and that they answer what a search from the start would answer as
the file grows, is cut short, is replaced or is rewritten."""

from __future__ import annotations

import base64
import json
import os
import threading
from pathlib import Path

import pytest

from sala_web import transcript as TR

PAD = "x" * 4000


def uid(n: int) -> str:
    return f"00000000-0000-4000-8000-{n:012x}"


def image_line(n: int, data: bytes, parent: int | None = None) -> bytes:
    content = [{"type": "text", "text": PAD},
               {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                            "data": base64.b64encode(data).decode()}}]
    row = {"parentUuid": None if parent is None else uid(parent), "type": "user", "uuid": uid(n),
           "message": {"content": content}}
    return json.dumps(row).encode() + b"\n"


def image(path: Path, n: int) -> bytes | None:
    got = TR.find_image(path, uid(n), 1, -1)
    return got and got[1]


class Reads:
    """Counts the bytes read from one file through Path.open."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
        self.n = 0
        self.lock = threading.Lock()
        real = Path.open

        def opened(p: Path, *args, **kwargs):
            f = real(p, *args, **kwargs)
            return Counted(f, self) if p == path else f

        monkeypatch.setattr(Path, "open", opened)

    def add(self, data: bytes) -> bytes:
        with self.lock:
            self.n += len(data)
        return data


class Counted:
    def __init__(self, f, reads: Reads) -> None:
        self.f, self.reads = f, reads

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.f.close()

    def __iter__(self):
        for line in self.f:
            yield self.reads.add(line)

    def read(self, *args):
        return self.reads.add(self.f.read(*args))

    def __getattr__(self, name):
        return getattr(self.f, name)


@pytest.fixture
def transcript(tmp_path: Path) -> Path:
    p = tmp_path / "t.jsonl"
    p.write_bytes(b"".join(image_line(n, b"img%d" % n) for n in range(500)))
    return p


def test_a_second_lookup_of_a_deep_image_does_not_read_the_lines_before_it(transcript, monkeypatch):
    assert image(transcript, 499) == b"img499"
    reads = Reads(monkeypatch, transcript)
    assert image(transcript, 498) == b"img498" and image(transcript, 499) == b"img499"
    assert reads.n < 6 * len(image_line(499, b"img499")), reads.n


def test_after_an_append_only_the_new_lines_are_read(transcript, monkeypatch):
    assert image(transcript, 499) == b"img499"
    new = image_line(500, b"new")
    with transcript.open("ab") as f:
        f.write(new)
    reads = Reads(monkeypatch, transcript)
    assert image(transcript, 500) == b"new"
    assert reads.n < 3 * len(new), reads.n


def test_an_unknown_uuid_is_searched_for_once(transcript, monkeypatch):
    assert image(transcript, 9999) is None
    reads = Reads(monkeypatch, transcript)
    assert image(transcript, 9999) is None
    assert reads.n < 1000, reads.n


def test_a_shallow_image_of_a_new_transcript_does_not_read_the_whole_file(transcript, monkeypatch):
    monkeypatch.setattr(TR, "INDEX_CHUNK", 64 << 10)
    reads = Reads(monkeypatch, transcript)
    assert image(transcript, 2) == b"img2"
    assert reads.n < transcript.stat().st_size / 10, reads.n


def test_lookups_at_once_read_the_file_once(transcript, monkeypatch):
    reads = Reads(monkeypatch, transcript)
    got: list[bytes | None] = []
    threads = [threading.Thread(target=lambda n=n: got.append(image(transcript, n))) for n in range(494, 500)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(got) == [b"img%d" % n for n in range(494, 500)]
    assert reads.n < 1.5 * transcript.stat().st_size, reads.n


def test_sent_files_and_markdown_images_are_not_searched_from_the_start_again(tmp_path, monkeypatch):
    p = tmp_path / "t.jsonl"
    row = {"type": "assistant", "uuid": uid(1000), "cwd": "/srv/demo/work", "message": {"content": [
        {"type": "tool_use", "name": TR.SI.TOOL_NAME, "input": {"files": ["/srv/demo/work/a.png"]}},
        {"type": "text", "text": "![a](/srv/demo/work/b.png)"}]}}
    p.write_bytes(b"".join(image_line(n, b"i") for n in range(500)) + json.dumps(row).encode() + b"\n")
    want = ("/srv/demo/work/a.png", "/srv/demo/work"), ("/srv/demo/work/b.png", "/srv/demo/work")
    assert (TR.find_sent_file(p, uid(1000), 0, 0), TR.find_md_image(p, uid(1000), 1, 0)) == want
    reads = Reads(monkeypatch, p)
    assert (TR.find_sent_file(p, uid(1000), 0, 0), TR.find_md_image(p, uid(1000), 1, 0)) == want
    assert reads.n < 2000, reads.n


@pytest.mark.parametrize("chunk", [100, 4 << 20], ids=["lines-longer-than-a-read", "one-read"])
def test_the_answer_follows_the_file(tmp_path, monkeypatch, chunk):
    monkeypatch.setattr(TR, "INDEX_CHUNK", chunk)
    p = tmp_path / "t.jsonl"
    p.write_bytes(image_line(1, b"one") + image_line(2, b"two", parent=1))
    assert image(p, 2) == b"two" and image(p, 1) == b"one" and image(p, 3) is None

    three = image_line(3, b"three", parent=2)
    with p.open("ab") as f:
        f.write(three[:-40])                                    # half written
    assert image(p, 3) is None and image(p, 2) == b"two"
    with p.open("ab") as f:
        f.write(three[-40:-1])                                  # whole, its newline not there yet
    assert image(p, 3) == b"three"
    with p.open("ab") as f:
        f.write(b"\n" + image_line(1, b"again", parent=3))      # a uuid written twice: the first line answers
    assert image(p, 3) == b"three" and image(p, 1) == b"one"

    os.truncate(p, len(image_line(1, b"one")))
    assert image(p, 2) is None and image(p, 1) == b"one"

    with p.open("r+b") as f:                                    # same inode, rewritten and longer than before
        f.write(image_line(4, b"four") + image_line(2, b"TWO") + image_line(5, b"five"))
    assert image(p, 1) is None and image(p, 2) == b"TWO" and image(p, 4) == b"four"

    other = tmp_path / "other.jsonl"                            # replaced by another file of the same length
    other.write_bytes(image_line(6, b"six!") + image_line(2, b"owt") + image_line(5, b"five"))
    os.replace(other, p)
    assert image(p, 4) is None and image(p, 2) == b"owt" and image(p, 6) == b"six!"


def test_a_nested_uuid_key_is_not_the_line(tmp_path):
    p = tmp_path / "t.jsonl"
    mention = json.dumps({"type": "system", "uuid": uid(1), "meta": {"uuid": uid(2)}}).encode() + b"\n"
    p.write_bytes(mention + image_line(2, b"two"))
    assert image(p, 2) == b"two" and image(p, 2) == b"two"


def test_only_so_many_transcripts_are_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(TR, "_indexes", {})
    paths = [tmp_path / f"{n}.jsonl" for n in range(TR.INDEX_FILES + 3)]
    for p in paths:
        p.write_bytes(image_line(1, b"one"))
        assert image(p, 1) == b"one"
    assert list(TR._indexes) == paths[3:]
