# flatten-json-to-csv

**Flatten nested JSON to CSV (or JSONL) with Python.** One file, standard library only, no packages to install. Nested objects become dotted columns (`customer.country`). Arrays can be numbered columns (`tags.0`), joined into one cell (`"gift, priority"`), stored as JSON text, or left as lists. You can also explode a nested list into one row per item.

Python 3.9 or newer. MIT licensed.

## Quick start

```bash
# arrays as numbered columns (tags.0, items.0.sku, ...)
python3 flatten_json.py samples/orders.json --out orders.csv

# scalar arrays joined into one cell; lists of objects still get numbered columns
python3 flatten_json.py samples/orders.json --arrays join --out orders.csv

# one output row per line item, then flatten the rest
python3 flatten_json.py samples/orders.json --explode items --out lines.csv

# prefix CSV text that starts with = + - @ so a spreadsheet keeps it as text
python3 flatten_json.py samples/orders.json --sanitize --out orders.csv

# JSON Lines out
python3 flatten_json.py samples/orders.json --arrays join --out orders.jsonl
```

Input can be a JSON array of objects, a single JSON object, or JSON Lines. Use `-` to read stdin. With no `--out`, CSV is written to stdout. A one-line JSON summary (`read`, `written`, `collisions`) goes to stderr.

## Array strategies

| `--arrays` | What happens |
|---|---|
| `index` (default) | `tags.0`, `tags.1`, `items.0.sku`. Column count grows with the longest list. An empty list adds no columns. |
| `join` | A list of plain values becomes one `"a, b"` cell. Lists of objects still use `index`, because joining objects would hide the structure. |
| `json` | The list is stored as JSON text in one cell. |
| `keep` | The list is left as a list (JSONL keeps it; CSV writes it as JSON text). |

## Other rules

- Nested object keys are joined with `--sep` (default `.`). If your keys themselves contain dots, pass a different separator so a literal key `"a.b"` and a nested `a -> b` do not collide.
- If flattening would write the same column twice, the later value wins and a warning is printed to stderr (and counted in the summary).
- `--explode PATH` emits one row per item in that list and drops the list from the output. A dict item is merged into the parent (item keys win on a name clash). A missing or empty list yields no rows for that parent.
- `--sanitize` applies only to CSV text cells that start with `=`, `+`, `-` or `@`. Real numbers (including negatives) are left alone.
- Columns in the CSV are the union of keys, in order of first appearance. `null` becomes an empty cell. A leftover list or object in a cell is written as JSON text.

## Limits

- Everything is read into memory.
- This script does not filter, sort, compute columns, or write Excel. Those are a few extra lines in your own code, or another tool.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

14 tests, all offline, standard library only. Last run on December 2, 2026: 14 passed on Python 3.13 on Linux. They cover the three array modes, empty objects and lists, key collisions, a custom separator, exploding a nested list, the formula prefix (including leaving numeric `-5` alone), JSON / JSONL input, and the CLI.

## License and disclaimers

MIT. See [LICENSE](LICENSE). This code and README were written with AI assistance. Author: fecklesspleb.

Disclosure: I (fecklesspleb) also built a hosted Apify Actor, [Dataset Transform](https://apify.com/fecklesspleb/dataset-transform), that covers this job and more. This script is separate and free.
