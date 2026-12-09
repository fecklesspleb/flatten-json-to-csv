#!/usr/bin/env python3
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import flatten_json as fj  # noqa: E402

ORDERS = [
    {
        "orderId": "A-1001",
        "customer": {"name": "Ada", "country": "UK"},
        "items": [
            {"sku": "lamp", "qty": 2, "price": 19.5},
            {"sku": "desk", "qty": 1, "price": 289},
        ],
        "tags": ["gift", "priority"],
    },
    {
        "orderId": "A-1002",
        "customer": {"name": "Linus", "country": "FI"},
        "items": [{"sku": "hub", "qty": 1, "price": 57}],
        "tags": [],
    },
]


class FlattenTests(unittest.TestCase):
    def test_index_columns(self):
        rows = [fj.flatten(o) for o in ORDERS]
        csv = fj.to_csv(rows)
        self.assertEqual(
            csv,
            "orderId,customer.name,customer.country,items.0.sku,items.0.qty,"
            "items.0.price,items.1.sku,items.1.qty,items.1.price,tags.0,tags.1\n"
            "A-1001,Ada,UK,lamp,2,19.5,desk,1,289,gift,priority\n"
            "A-1002,Linus,FI,hub,1,57,,,,,\n",
        )

    def test_join_scalar_arrays(self):
        rows = [fj.flatten(o, arrays="join") for o in ORDERS]
        csv = fj.to_csv(rows)
        self.assertEqual(
            csv,
            "orderId,customer.name,customer.country,items.0.sku,items.0.qty,"
            "items.0.price,items.1.sku,items.1.qty,items.1.price,tags\n"
            "A-1001,Ada,UK,lamp,2,19.5,desk,1,289,\"gift, priority\"\n"
            "A-1002,Linus,FI,hub,1,57,,,,\n",
        )

    def test_json_arrays(self):
        row = fj.flatten(ORDERS[0], arrays="json")
        self.assertEqual(row["tags"], '["gift", "priority"]')
        self.assertIn("lamp", row["items"])

    def test_keep_arrays(self):
        row = fj.flatten(ORDERS[0], arrays="keep")
        self.assertEqual(row["tags"], ["gift", "priority"])
        csv = fj.to_csv([row])
        self.assertIn("gift", csv)
        self.assertIn("priority", csv)
        self.assertIn("lamp", csv)

    def test_empty_object_and_list(self):
        row = fj.flatten({"id": 1, "meta": {}, "tags": []})
        self.assertEqual(row["id"], 1)
        self.assertIsNone(row["meta"])
        self.assertNotIn("tags", row)

    def test_collision_list_and_later_wins(self):
        collisions = []
        row = fj.flatten({"a.b": 1, "a": {"b": 2}}, collisions=collisions)
        self.assertEqual(row, {"a.b": 2})
        self.assertEqual(collisions, [("a.b", 1, 2)])

    def test_custom_separator_avoids_collision(self):
        collisions = []
        row = fj.flatten({"a.b": 1, "a": {"b": 2}}, sep="__", collisions=collisions)
        self.assertEqual(row, {"a.b": 1, "a__b": 2})
        self.assertEqual(collisions, [])

    def test_sanitize_formulas_leaves_numbers(self):
        csv = fj.to_csv([{"note": "=1+1", "name": "x", "n": -5}], sanitize=True)
        self.assertEqual(csv, "note,name,n\n'=1+1,x,-5\n")

    def test_sanitize_plus_minus_at(self):
        csv = fj.to_csv(
            [{"a": "+cmd", "b": "-5", "c": "@sum", "d": "ok"}],
            sanitize=True,
        )
        self.assertEqual(csv, "a,b,c,d\n'+cmd,'-5,'@sum,ok\n")

    def test_explode_items(self):
        lines = fj.explode(ORDERS, "items")
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0]["sku"], "lamp")
        self.assertEqual(lines[0]["orderId"], "A-1001")
        self.assertNotIn("items", lines[0])
        self.assertEqual(lines[0]["customer"]["country"], "UK")
        totals = [
            {**l, "lineTotal": l["qty"] * l["price"]}
            for l in lines
        ]
        big = [l for l in totals if l["lineTotal"] >= 50]
        big.sort(key=lambda l: l["lineTotal"], reverse=True)
        self.assertEqual([l["sku"] for l in big], ["desk", "hub"])
        self.assertEqual(big[0]["lineTotal"], 289)
        self.assertEqual(big[1]["lineTotal"], 57)

    def test_explode_empty_or_missing_yields_nothing(self):
        self.assertEqual(fj.explode([{"id": 1, "items": []}], "items"), [])
        self.assertEqual(fj.explode([{"id": 1}], "items"), [])

    def test_load_array_object_and_jsonl(self):
        self.assertEqual(len(fj.load_records(json.dumps(ORDERS))), 2)
        self.assertEqual(fj.load_records('{"id": 1}')[0]["id"], 1)
        rows = fj.load_records('{"id": 1}\n{"id": 2}\n')
        self.assertEqual([r["id"] for r in rows], [1, 2])

    def test_cli_join_to_stdout(self):
        sample = ROOT / "samples" / "orders.json"
        buf = io.StringIO()
        err = io.StringIO()
        with patch("sys.stdout", buf), patch("sys.stderr", err):
            rc = fj.main([str(sample), "--arrays", "join"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("orderId,customer.name,customer.country", out)
        self.assertIn('"gift, priority"', out)
        self.assertIn("A-1002,Linus,FI,hub,1,57,,,,\n", out)
        self.assertIn('"written": 2', err.getvalue())

    def test_cli_explode_and_jsonl(self):
        sample = ROOT / "samples" / "orders.json"
        with tempfile.TemporaryDirectory() as td:
            dest = os.path.join(td, "lines.jsonl")
            err = io.StringIO()
            with patch("sys.stderr", err):
                rc = fj.main([str(sample), "--explode", "items", "--out", dest])
            self.assertEqual(rc, 0)
            lines = Path(dest).read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 3)
            first = json.loads(lines[0])
            self.assertEqual(first["sku"], "lamp")
            self.assertNotIn("items", first)
            self.assertIn('"written": 3', err.getvalue())


if __name__ == "__main__":
    unittest.main()
