"""Merge the records of the single query from OpenAlex, arXiv, Scopus and Web of Science,
and remove duplicates.

Scopus and WoS: related_work/scopus_single.txt and wos_single.txt if they exist;
otherwise the nine exports of the preliminary search (stand-in, flagged).

Usage: python -I -B review_merge.py <related_work dir> <single dir> <out.json>
"""
import difflib
import glob
import importlib.util
import json
import os
import re
import sys
import unicodedata

rw, single, out = sys.argv[1:4]
spec = importlib.util.spec_from_file_location("dbm_parsers", os.path.join(os.path.dirname(os.path.abspath(__file__)), "parsers.py"))
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)


def ntitle(t):
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def ndoi(d):
    d = (d or "").strip().lower()
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", d)


def arxiv_id(s):
    m = re.search(r"(\d{4}\.\d{4,5})", s or "")
    return m.group(1) if m else ""


recs = []
# ---- OpenAlex
oa = json.load(open(os.path.join(single, "openalex.json")))
for w in oa["records"]:
    ids = w.get("ids") or {}
    doi = ndoi(w.get("doi"))
    ax = arxiv_id(doi) if doi.startswith("10.48550/arxiv") else ""
    recs.append(dict(src="OpenAlex", id=w["id"], doi=doi, arxiv=ax, title=w.get("title") or "",
                     year=w.get("publication_year"), type=w.get("type") or "", venue=w.get("venue") or "",
                     abstract=w.get("abstract") or "", keywords=""))
# ---- arXiv
ar = json.load(open(os.path.join(single, "arxiv.json")))
for e in ar["records"]:
    recs.append(dict(src="arXiv", id=e["id"], doi=ndoi(e.get("doi")), arxiv=arxiv_id(e["id"]), title=e["title"],
                     year=int(e["published"][:4]), type="preprint", venue=e.get("journal_ref") or "arXiv",
                     abstract=e["abstract"], keywords=""))
# ---- Scopus and WoS
stand_in = not (os.path.exists(os.path.join(rw, "scopus_single.txt")) and os.path.exists(os.path.join(rw, "wos_single.txt")))
if stand_in:
    files = [("Scopus", f) for f in sorted(glob.glob(os.path.join(rw, "scopus_q*.txt")))] + \
            [("WoS", f) for f in sorted(glob.glob(os.path.join(rw, "wos_q*.txt")))]
else:
    files = [("Scopus", os.path.join(rw, "scopus_single.txt")), ("WoS", os.path.join(rw, "wos_single.txt"))]
raw_counts = {"OpenAlex": len(oa["records"]), "arXiv": len(ar["records"]), "Scopus": 0, "WoS": 0}
seen_db = {"Scopus": set(), "WoS": set()}
for db, f in files:
    rs = P.parse_scopus(f, 0) if db == "Scopus" else P.parse_wos(f, 0)
    for r in rs:
        if r["id"] in seen_db[db]:      # same record in two of the nine exports
            continue
        seen_db[db].add(r["id"])
        raw_counts[db] += 1
        ax = ""
        recs.append(dict(src=db, id=r["id"], doi=r["doi"], arxiv=ax, title=r["title"], year=r["year"],
                         type=r["type"], venue=r["source"], abstract=r["abstract"], keywords=r["keywords"]))

# ---- duplicates: DOI, arXiv id, same title, or nearly the same title (published version of a preprint)
n = len(recs)
parent = list(range(n))


def find(i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def union(i, j):
    a, b = find(i), find(j)
    if a != b:
        parent[a] = b


idx = {}
for i, r in enumerate(recs):
    keys = []
    if r["doi"]:
        keys.append("doi:" + r["doi"])
    if r["arxiv"]:
        keys.append("ax:" + r["arxiv"])
    t = ntitle(r["title"])
    if len(t) >= 25:
        keys.append("t:" + t)
    for k in keys:
        if k in idx:
            union(i, idx[k])
        else:
            idx[k] = i
titles = [(i, ntitle(r["title"])) for i, r in enumerate(recs) if len(ntitle(r["title"])) >= 25]
near = []
for a in range(len(titles)):
    for b in range(a + 1, len(titles)):
        i, ti = titles[a]
        j, tj = titles[b]
        if find(i) == find(j) or abs(len(ti) - len(tj)) > 25:
            continue
        if ti[:12] != tj[:12] and ti[-12:] != tj[-12:]:
            continue
        # only a preprint and its published version
        pre = lambda r: r["src"] == "arXiv" or r["type"] == "preprint" or r["doi"].startswith("10.48550")
        if not (pre(recs[i]) ^ pre(recs[j])):
            continue
        if difflib.SequenceMatcher(None, ti, tj).ratio() > 0.92:
            union(i, j)
            near.append((recs[i]["title"], recs[j]["title"]))

groups = {}
for i in range(n):
    groups.setdefault(find(i), []).append(i)

unique = []
for g, members in groups.items():
    rs = [recs[i] for i in members]
    best = max(rs, key=lambda r: (bool(r["title"]), len(r["abstract"]), r["src"] in ("Scopus", "WoS")))
    u = dict(key="", title=best["title"] or next((r["title"] for r in rs if r["title"]), ""),
             year=min((r["year"] for r in rs if r["year"]), default=None),
             doi=next((r["doi"] for r in rs if r["doi"] and not r["doi"].startswith("10.48550")), "") or next((r["doi"] for r in rs if r["doi"]), ""),
             arxiv=next((r["arxiv"] for r in rs if r["arxiv"]), ""),
             types=sorted({r["type"] for r in rs if r["type"]}), venue=best["venue"],
             abstract=max((r["abstract"] for r in rs), key=len), keywords=max((r["keywords"] for r in rs), key=len),
             srcs=sorted({r["src"] for r in rs}), ids=sorted({r["id"] for r in rs}))
    # records that are not documents: removed before screening
    nondoc = {"dataset", "software", "peer-review", "erratum", "editorial", "study-registration", "paratext",
              "Conference review", "Awarded Grant", "retraction", "letter"}
    u["nondoc"] = bool(u["types"]) and all(t in nondoc for t in u["types"]) or bool(re.match(r"^(correction|erratum|corrigendum)\b", u["title"].lower()))
    u["key"] = ("doi:" + u["doi"]) if u["doi"] else (("ax:" + u["arxiv"]) if u["arxiv"] else "t:" + ntitle(u["title"]))
    unique.append(u)

json.dump(dict(stand_in=stand_in, raw_counts=raw_counts, n_records=n, unique=unique, near=near),
          open(out, "w"), ensure_ascii=False, indent=1)
print("Scopus and WoS:", "STAND-IN (nine preliminary queries)" if stand_in else "single query")
print("records per source:", raw_counts, "total", n)
print("unique:", len(unique), " duplicates removed:", n - len(unique))
print("near-duplicate titles joined:", len(near))
for a, b in near[:30]:
    print("   ", a[:80], "||", b[:80])
from collections import Counter
print("sources of unique records:", Counter("+".join(u["srcs"]) for u in unique).most_common())
print("types:", Counter(t for u in unique for t in u["types"]).most_common())
print("without abstract:", sum(1 for u in unique if not u["abstract"].strip()))
print("not documents:", sum(1 for u in unique if u["nondoc"]), Counter("/".join(u["types"]) for u in unique if u["nondoc"]).most_common())
print("type other:", [(u["title"][:70], u["venue"][:30]) for u in unique if u["types"] == ["other"]][:15])
