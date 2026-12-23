"""Private portable research bundles. Never extract arbitrary archive paths."""
import argparse
import gzip
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from app.research.experiments import (
    LIMIT,
    directory,
    encode,
    index_record,
    load,
    store,
    write_index,
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify(bundle):
    if bundle.get("version") != 1:
        raise ValueError("Unsupported research format")
    for group in ("datasets", "experiments"):
        for key, value in bundle[group].items():
            if digest(encode(value)) != key:
                raise ValueError("Research checksum mismatch")
            if group == "experiments" and "dataset_id" in value and value["dataset_id"] not in bundle["datasets"]:
                raise ValueError("Missing experiment dataset")
    for identity, item in bundle.get("annotations", {}).items():
        if identity not in bundle["experiments"] or not isinstance(item, dict) or any(
            not isinstance(item.get(key), str) or len(item[key]) > size
            for key, size in (("title", 100), ("notes", 1200))
        ):
            raise ValueError("Invalid experiment annotation")
    for key, study in bundle["studies"].items():
        if digest(study["manifest"].encode()) != key:
            raise ValueError("Study identity mismatch")
        refs = json.loads(study["manifest"]).get("inputs", {})
        for ref in refs.values():
            if ref not in bundle.get("study_inputs", {}) or digest(encode(bundle["study_inputs"][ref])) != ref:
                raise ValueError("Study input mismatch")
        for number, outcome, checksum in study["trials"]:
            if digest(f"{key}/{number}/{outcome}".encode()) != checksum:
                raise ValueError("Study trial mismatch")


def export_bundle(database: Path, target: Path, studies: Path | None = None):
    folder = directory(database)
    bundle: dict = dict(version=1, experiments={}, datasets={}, studies={}, study_inputs={}, annotations={})
    if folder.is_symlink():
        raise ValueError("Invalid experiment root")
    for path in folder.glob("*.json.gz"):
        key = path.name.removesuffix(".json.gz")
        record = load(folder, key)
        bundle["experiments"][key] = record
        metadata = index_record(folder, key)
        if metadata.get("title") or metadata.get("notes"):
            bundle["annotations"][key] = {field: str(metadata.get(field) or "") for field in ("title", "notes")}
        if "dataset_id" in record:
            ref = record["dataset_id"]
            if ref not in bundle["datasets"]:
                bundle["datasets"][ref] = load(folder / "datasets", ref)
    if studies:
        for path in studies.glob("*.sqlite3"):
            if path.is_symlink() or not re.fullmatch("[0-9a-f]{64}", path.stem):
                raise ValueError("Unexpected study file")
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                db.execute("BEGIN")
                bundle["studies"][path.stem] = dict(
                    manifest=db.execute("SELECT manifest FROM plan WHERE id=1").fetchone()[0],
                    trials=db.execute("SELECT id,outcome,checksum FROM trials ORDER BY id").fetchall())
            refs = json.loads(bundle["studies"][path.stem]["manifest"]).get("inputs", {})
            for ref in refs.values():
                bundle["study_inputs"][ref] = load(studies / "inputs", ref)
    verify(bundle)
    data = encode(bundle)
    if len(data) > LIMIT:
        raise ValueError("Bundle exceeds 128 MiB")
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged = Path(tmp) / "bundle"
        with gzip.open(staged, "wb") as stream:
            stream.write(digest(data).encode() + data)
        staged.chmod(0o600)
        os.link(staged, target)


def restore_bundle(database: Path, source: Path, *, apply=False):
    with gzip.open(source, "rb") as stream:
        checksum, data = stream.read(64), stream.read(LIMIT + 1)
    if len(data) > LIMIT or digest(data).encode() != checksum:
        raise ValueError("Invalid bundle size or checksum")
    bundle = json.loads(data)
    verify(bundle)
    root = directory(database)
    if root.is_symlink():
        raise ValueError("Invalid experiment root")
    for group in ("datasets", "experiments"):
        folder = root / "datasets" if group == "datasets" else root
        if folder.is_symlink():
            raise ValueError("Invalid research folder")
        for key in bundle[group]:
            if (folder / (key + ".json.gz")).exists():
                load(folder, key)
    studies = database.with_name(database.name + ".studies")
    if studies.is_symlink() or any((studies / (k + ".sqlite3")).exists() for k in bundle["studies"]):
        raise ValueError("Restore studies into a fresh destination")
    if apply:
        for group in ("datasets", "experiments"):
            for record in bundle[group].values():
                store(root / "datasets" if group == "datasets" else root, record)
        for key, annotation in bundle.get("annotations", {}).items():
            if not (root / "index" / (key + ".json")).exists():
                write_index(root, key, {**bundle["experiments"][key], **annotation})
        for snapshot in bundle.get("study_inputs", {}).values():
            store(studies / "inputs", snapshot)
        for key, study in bundle["studies"].items():
            studies.mkdir(mode=0o700, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=studies) as tmp:
                staged = Path(tmp) / "study"
                with closing(sqlite3.connect(staged)) as db, db:
                    db.execute("CREATE TABLE plan (id INTEGER PRIMARY KEY, manifest TEXT NOT NULL)")
                    db.execute("CREATE TABLE trials (id INTEGER PRIMARY KEY, outcome TEXT, checksum TEXT)")
                    db.execute("INSERT INTO plan VALUES (1,?)", (study["manifest"],))
                    db.executemany("INSERT INTO trials VALUES (?,?,?)", study["trials"])
                staged.chmod(0o600)
                os.link(staged, studies / (key + ".sqlite3"))
    return {key: len(bundle[key]) for key in ("experiments", "datasets", "studies")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("export", "preview", "restore"))
    parser.add_argument("database", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--studies", type=Path)
    args = parser.parse_args()
    if args.action == "export":
        export_bundle(args.database, args.bundle, args.studies)
    else:
        print(restore_bundle(args.database, args.bundle, apply=args.action == "restore"))
