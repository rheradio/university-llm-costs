#!/usr/bin/env python3
"""Lists of the records that Scopus and Web of Science returned, without the parts that their licences do not let us share.

The plain-text exports of both databases contain abstracts, keywords and author data, which may not be redistributed.
These lists keep only what identifies each record: its identifier in the database, DOI, title, year, source and
document type. Run from this folder:

    python export_lists.py ../related_work raw     # writes raw/scopus.csv and raw/wos.csv
"""
import csv
import re
import sys
from pathlib import Path

from parsers import parse_scopus, parse_wos

FIELDS = ["id", "doi", "title", "year", "source", "type"]


def write(records, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        for r in records:
            row = {k: r.get(k, "") or "" for k in FIELDS}
            row["source"] = re.sub(r",?\s*Cited \d+ times?\.?", "", row["source"]).strip().rstrip(",")  # Scopus metric
            w.writerow(row)
    print(f"{path}: {len(records)} records")


if __name__ == "__main__":
    exports, out = Path(sys.argv[1]), Path(sys.argv[2])
    write(parse_scopus(exports / "scopus_single.txt", "single"), out / "scopus.csv")
    write(parse_wos(exports / "wos_single.txt", "single"), out / "wos.csv")
