"""Generate the synthetic linkage datasets bundled with IDEM Lab (deterministic, seed 20261210).

All names and addresses are invented. Output: linkage_left.csv (source "crm"),
linkage_right.csv (source "shipments"), linkage_truth.csv (left_id,right_id).

    python -I tools/build_lab_fixtures.py src/idem/web/fixtures
"""

from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

ADJ = [
    "Alder",
    "Birchwood",
    "Cobalt",
    "Delta Ridge",
    "Ember",
    "Falcon Creek",
    "Granite",
    "Harbor Point",
    "Ivory",
    "Juniper",
    "Keystone",
    "Lumen",
    "Maple Leaf",
    "Nimbus",
    "Onyx",
    "Pinecrest",
    "Quarry",
    "Redwood",
    "Silverline",
    "Tidewater",
    "Umberfield",
    "Valewood",
]
NOUN = [
    "Logistics",
    "Freight",
    "Supply",
    "Foods",
    "Medical",
    "Textiles",
    "Robotics",
    "Paper",
    "Tools",
    "Packaging",
]
TYPE = ["Inc", "LLC", "Corporation", "Company", "Ltd"]
STREETS = ["Oak", "Maple", "Market", "Harbor", "Mill", "Cedar", "River", "Station", "Union", "Lake"]
SUFFIX = [
    ("Street", "St"),
    ("Avenue", "Ave"),
    ("Road", "Rd"),
    ("Boulevard", "Blvd"),
    ("Drive", "Dr"),
]
CITIES = [
    ("Philadelphia", "PA", "191"),
    ("Boston", "MA", "021"),
    ("Portland", "ME", "041"),
    ("Austin", "TX", "787"),
    ("Denver", "CO", "802"),
    ("Columbus", "OH", "432"),
]
HEADER = ["id", "name", "street", "city", "state", "postal_code"]


def typo(rng: random.Random, text: str) -> str:
    letters = [i for i in range(len(text) - 1) if text[i].isalpha() and text[i + 1].isalpha()]
    if not letters:
        return text
    i = rng.choice(letters)
    return text[:i] + text[i + 1] + text[i] + text[i + 2 :]


def main(out: Path) -> None:
    rng = random.Random(20261210)
    left = []
    used = set()
    while len(left) < 40:
        name = f"{rng.choice(ADJ)} {rng.choice(NOUN)} {rng.choice(TYPE)}"
        if name in used:
            continue
        used.add(name)
        city, state, prefix = rng.choice(CITIES)
        long_suffix, short_suffix = rng.choice(SUFFIX)
        left.append(
            {
                "id": f"C{len(left) + 1:04d}",
                "name": name,
                "street": f"{rng.randint(10, 9900)} {rng.choice(STREETS)} {long_suffix}",
                "city": city,
                "state": state,
                "postal_code": f"{prefix}{rng.randint(1, 99):02d}",
                "_short": short_suffix,
                "_long": long_suffix,
            }
        )
    right, truth = [], []

    def add(row: dict[str, str], match: str | None) -> None:
        row = {"id": f"S{len(right) + 1:05d}", **{k: row[k] for k in HEADER[1:]}}
        right.append(row)
        if match:
            truth.append((match, row["id"]))

    for rec in rng.sample(left, 30):
        variant = dict(rec)
        kind = rng.choice(
            ["case", "abbrev", "typo", "drop_type", "zip4", "missing_zip", "street_abbrev"]
        )
        if kind == "case":
            variant["name"] = rec["name"].upper()
        elif kind == "abbrev":
            variant["name"] = (
                rec["name"]
                .replace("Corporation", "Corp")
                .replace("Company", "Co")
                .replace("Limited", "Ltd")
            )
        elif kind == "typo":
            variant["name"] = typo(rng, rec["name"])
        elif kind == "drop_type":
            variant["name"] = rec["name"].rsplit(" ", 1)[0]
        elif kind == "zip4":
            variant["postal_code"] = f"{rec['postal_code']}-{rng.randint(1000, 9999)}"
        elif kind == "missing_zip":
            variant["postal_code"] = ""
        variant["street"] = (
            rec["street"].replace(rec["_long"], rec["_short"])
            if kind == "street_abbrev" or rng.random() < 0.4
            else rec["street"]
        )
        add(variant, rec["id"])
        if rng.random() < 0.15:  # a second shipment for the same customer (duplicate within right)
            dup = dict(variant)
            dup["name"] = variant["name"].upper()
            add(dup, rec["id"])
    for rec in rng.sample(left, 6):  # hard negatives: same address, different company
        other = f"{rng.choice(ADJ)} {rng.choice(NOUN)} {rng.choice(TYPE)}"
        add({**rec, "name": other}, None)
    for rec in rng.sample(left, 4):  # hard negatives: same name, different city
        city, state, prefix = rng.choice([c for c in CITIES if c[0] != rec["city"]])
        add(
            {
                **rec,
                "city": city,
                "state": state,
                "postal_code": f"{prefix}{rng.randint(1, 99):02d}",
                "street": f"{rng.randint(10, 9900)} {rng.choice(STREETS)} {rng.choice(SUFFIX)[1]}",
            },
            None,
        )
    while len(right) < 55:  # unrelated shipments
        city, state, prefix = rng.choice(CITIES)
        add(
            {
                "name": f"{rng.choice(ADJ)} {rng.choice(NOUN)} {rng.choice(TYPE)}",
                "street": f"{rng.randint(10, 9900)} {rng.choice(STREETS)} {rng.choice(SUFFIX)[0]}",
                "city": city,
                "state": state,
                "postal_code": f"{prefix}{rng.randint(1, 99):02d}",
            },
            None,
        )
    rng.shuffle(right)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("linkage_left.csv", left), ("linkage_right.csv", right)):
        with (out / name).open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, HEADER, extrasaction="ignore", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    with (out / "linkage_truth.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(["left_id", "right_id"])
        writer.writerows(sorted(truth))
    print(f"left={len(left)} right={len(right)} true_pairs={len(truth)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
