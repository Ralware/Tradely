"""Read index entries and Git blobs without opening working-tree files."""
from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path


def git_output(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=root)


def entries(root: Path) -> Iterator[tuple[str, str, str]]:
    for record in git_output(root, "ls-files", "--stage", "-z").split(b"\0"):
        if record:
            header, path = record.split(b"\t", 1)
            mode, oid, _ = header.decode("ascii").split()
            yield path.decode("utf-8", "surrogateescape"), mode, oid


def changed_entries(root: Path, revisions: str) -> Iterator[tuple[str, str, str]]:
    """Include intermediate commit content even when the tip removed it."""
    commits = git_output(root, "rev-list", "--end-of-options", revisions, "--").splitlines()
    seen: set[tuple[str, str, str]] = set()
    for commit in commits:
        output = git_output(root, "diff-tree", "--root", "-m", "-r", "--no-commit-id",
                            "--no-renames", "--raw", "-z", commit.decode("ascii"))
        fields = output.split(b"\0")
        for header, path in zip(fields[::2], fields[1::2]):
            _, mode, _, oid, _ = header.decode("ascii").split()
            entry = (path.decode("utf-8", "surrogateescape"), mode, oid)
            if mode != "000000" and entry not in seen:
                seen.add(entry)
                yield entry


def objects(root: Path, requests: Iterator[str], *, content: bool) -> Iterator[int | bytes]:
    """Read a single Git process, draining each response before sending another."""
    mode = "--batch" if content else "--batch-check"
    with subprocess.Popen(["git", "cat-file", mode], cwd=root,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        assert proc.stdin is not None and proc.stdout is not None
        for oid in requests:
            proc.stdin.write(oid.encode("ascii") + b"\n")
            proc.stdin.flush()
            header = proc.stdout.readline().split()
            if len(header) != 3 or header[1] != b"blob":
                raise RuntimeError("Git index entry does not resolve to a blob")
            size = int(header[2])
            if not content:
                yield size
                continue
            blob = proc.stdout.read(size)
            if len(blob) != size or proc.stdout.read(1) != b"\n":
                raise RuntimeError("Incomplete Git blob response")
            yield blob
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("Git blob inspection failed")
