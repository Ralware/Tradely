"""Local, immutable compressed research records, independent of the portfolio schema."""
import gzip
import hashlib
import json
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path

ENGINE_VERSION = "2.0.0"


@lru_cache(maxsize=1)
def source_digest() -> str:
    root = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def archive(database: Path, result: dict, parameters: dict) -> str:
    directory = database.parent / (database.name + ".experiments")
    directory.mkdir(mode=0o700, exist_ok=True)
    result.update(engine_version=ENGINE_VERSION, source_digest=source_digest(),
                  parameters=parameters, random_seed=None)
    data = json.dumps(result, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    identity = hashlib.sha256(data).hexdigest()
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
        path = Path(temp.name)
    try:
        with gzip.open(path, "wb", compresslevel=3) as stream:
            stream.write(data)
        os.replace(path, directory / (identity + ".json.gz"))
    finally:
        path.unlink(missing_ok=True)
    return identity


def reopen(database: Path, identity: str) -> dict:
    if not re.fullmatch("[0-9a-f]{64}", identity):
        raise ValueError("Invalid experiment ID")
    path = database.parent / (database.name + ".experiments") / (identity + ".json.gz")
    with gzip.open(path, "rb") as stream:
        data = stream.read(128 * 1024 * 1024 + 1)
    if hashlib.sha256(data).hexdigest() != identity:
        raise ValueError("Experiment integrity failure")
    return {**json.loads(data), "experiment_id": identity}
