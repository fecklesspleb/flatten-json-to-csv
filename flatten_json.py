#!/usr/bin/env python3
"""Flatten nested JSON records into CSV or JSONL. Standard library only.

Read a JSON array, a single JSON object, or JSON Lines. Nested objects become
dotted columns (customer.country). Arrays can be numbered columns, joined into
one cell, or stored as JSON text. Optionally explode a nested list into one
row per item. Text that starts with = + - @ can be prefixed so a spreadsheet
does not treat it as a formula.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from typing import Any, Iterable

FORMULA_PREFIXES = "=+-@"


def flatten(obj, sep=".", arrays="index", prefix="", collisions=None):
    """Flatten nested dicts/lists into one level.

    arrays: 'index' (tags.0), 'join' ("a, b" for scalar lists), 'json',
    or 'keep' (leave the list as a list; CSV will then write it as JSON text).
    If collisions is a list, each overwrite appends (key, old, new).
    """
    if arrays not in ("index", "join", "json", "keep"):
        raise ValueError(f"unknown arrays mode: {arrays!r}")
    out = {}

    def put(key, value):
        if key in out:
            if collisions is not None:
                collisions.append((key, out[key], value))
            else:
                print(f"  collision on {key!r}: {out[key]!r} replaced by {value!r}",
                      file=sys.stderr)
        out[key] = value

    def walk(v, key):
        if isinstance(v, dict):
            if not v and key:
                put(key, None)
            for k, x in v.items():
                walk(x, f"{key}{sep}{k}" if key else str(k))
        elif isinstance(v, list):
            scalars = all(not isinstance(i, (dict, list)) for i in v)
            if arrays == "join" and scalars:
                put(key, ", ".join(map(str, v)))
            elif arrays == "json":
                put(key, json.dumps(v))
            elif arrays == "keep":
                put(key, v)
            else:
                # An empty list adds no columns in index mode; other rows
                # that have longer lists already defined the numbered keys.
                for i, x in enumerate(v):
                    walk(x, f"{key}{sep}{i}")
        else:
            put(key, v)

    walk(obj, prefix)
    return out


def neutralize(v):
    """Spreadsheets run text that starts with = + - @ as a formula. Prefix an apostrophe."""
    return "'" + v if isinstance(v, str) and v[:1] in FORMULA_PREFIXES else v


def csv_cell(v):
    """Value written into a CSV cell. Nested leftovers become JSON text."""
    if v is None:
        return ""
    if isinstance(v, (dict, list)):
        return json.dumps(v)
    return v


def to_csv(rows, sanitize=False):
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for r in rows:
        out = {}
        for k, v in r.items():
            v = csv_cell(v)
            out[k] = neutralize(v) if sanitize else v
        w.writerow(out)
    return buf.getvalue()


def _get_path(obj, path, sep="."):
    cur = obj
    for part in path.split(sep):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return _MISSING
    return cur


_MISSING = object()


def explode(rows, path, sep="."):
    """Emit one row per item in the list at `path`, copying parent fields.

    The list itself is removed from each output row. A dict item is merged
    into the parent (item keys win on a clash). A scalar item is stored under
    the last segment of the path. An empty or missing list yields no rows.
    """
    out = []
    last = path.split(sep)[-1]
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("explode expects a list of objects")
        items = _get_path(row, path, sep)
        if items is _MISSING or items is None:
            continue
        if not isinstance(items, list):
            raise TypeError(f"{path!r} is not a list")
        for item in items:
            new = {k: v for k, v in row.items() if k != path}
            # If the path is nested (customer.tags), drop only the top-level
            # key when it is a top-level list; for a nested path, leave the
            # parent object in place and also write the exploded value.
            if sep in path:
                # Keep the parent object; the exploded column is added below.
                new = dict(row)
            if isinstance(item, dict):
                clash = [k for k in item if k in new]
                new.update(item)
                if clash:
                    print(
                        f"  explode overlap on {clash}: item keys used",
                        file=sys.stderr,
                    )
            else:
                new[last] = item
            # Drop the original list so it is not flattened into columns later.
            _drop_path(new, path, sep)
            out.append(new)
    return out


def _drop_path(obj, path, sep="."):
    parts = path.split(sep)
    cur = obj
    for part in parts[:-1]:
        if not isinstance(cur, dict) or part not in cur:
            return
        # Copy nested dicts so we do not mutate the input row's children.
        child = cur[part]
        if isinstance(child, dict):
            cur[part] = dict(child)
            cur = cur[part]
        else:
            return
    if isinstance(cur, dict):
        cur.pop(parts[-1], None)


def load_records(raw: str, source_name: str = "input"):
    """Parse a JSON array, a JSON object, or JSON Lines into a list of dicts."""
    text = raw.strip()
    if not text:
        raise ValueError(f"{source_name} is empty")
    if text[0] == "[":
        data = json.loads(text)
        if not isinstance(data, list):
            raise TypeError(f"{source_name} must be a JSON array of objects")
        for i, item in enumerate(data):
            if not isinstance(item, dict):
                raise TypeError(f"{source_name} item {i} is not an object")
        return data
    if text[0] == "{":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            if "Extra data" not in str(e):
                raise
        else:
            if isinstance(data, dict):
                return [data]
            raise TypeError(f"{source_name} must be a JSON object or array of objects")
    rows = []
    for i, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            raise TypeError(f"{source_name} line {i} is not an object")
        rows.append(item)
    if not rows:
        raise ValueError(f"{source_name} is empty")
    return rows


def transform(rows, arrays="index", sep=".", explode_path=None, flatten_rows=True):
    collisions = []
    work = list(rows)
    if explode_path:
        work = explode(work, explode_path, sep=sep)
    if flatten_rows:
        work = [flatten(r, sep=sep, arrays=arrays, collisions=collisions) for r in work]
    return work, collisions


def main(argv: Iterable[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Flatten nested JSON to CSV or JSONL (standard library only)."
    )
    p.add_argument("input", help="JSON or JSONL file, or - for stdin")
    p.add_argument(
        "--arrays",
        choices=("index", "join", "json", "keep"),
        default="index",
        help="how to flatten arrays (default: index, e.g. tags.0)",
    )
    p.add_argument("--sep", default=".", help="separator for nested keys (default: .)")
    p.add_argument(
        "--explode",
        metavar="PATH",
        help="one output row per item in this nested list (e.g. items)",
    )
    p.add_argument(
        "--sanitize",
        action="store_true",
        help="prefix CSV text starting with = + - @ so spreadsheets keep it as text",
    )
    p.add_argument(
        "--out",
        help="output file ending in .csv or .jsonl; default: CSV on stdout",
    )
    args = p.parse_args(list(argv) if argv is not None else None)

    if args.input == "-":
        raw = sys.stdin.read()
        source = "stdin"
    else:
        with open(args.input, encoding="utf-8") as f:
            raw = f.read()
        source = args.input

    rows = load_records(raw, source)
    work, collisions = transform(
        rows, arrays=args.arrays, sep=args.sep, explode_path=args.explode
    )
    for key, old, new in collisions:
        print(f"  collision on {key!r}: {old!r} replaced by {new!r}", file=sys.stderr)

    out = args.out or ""
    if out.endswith(".jsonl"):
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in work)
    else:
        text = to_csv(work, sanitize=args.sanitize)

    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    else:
        sys.stdout.write(text)

    summary = {"read": len(rows), "written": len(work), "collisions": len(collisions)}
    print(json.dumps(summary), file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
