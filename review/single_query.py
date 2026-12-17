"""The single search query, written once and translated to the four sources.
Runs OpenAlex and arXiv in full and saves the records.

Usage: python -I -B single_query.py <out dir> [print]
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

# ---- concept blocks (forms for sources without wildcards; Scopus and WoS use wildcards)
A = ["language model", "language models", "LLM", "LLMs", "generative AI", "GenAI"]
B = ["university", "universities", "campus", "higher education"]
H = ["on-prem", "on-premise", "on-premises", "self-hosted", "self-hosting", "locally hosted", "locally deployed",
     "local deployment", "local LLM", "local LLMs", "university-hosted", "in-house"]
D = ["total cost of ownership", "cost analysis", "cost model", "cost models", "cost management", "cost-benefit",
     "break-even", "cost per student", "per student per", "cost comparison", "economic analysis",
     "deployment cost", "deployment costs", "infrastructure cost", "infrastructure costs"]
E1 = ["open-weight", "open-source"]
E2 = ["infrastructure", "GPU", "GPUs", "deployment"]
F = ["sovereign AI", "AI sovereignty", "digital sovereignty"]

# Scopus and Web of Science: wildcards, plurals found by the databases themselves
W = dict(
    A=['"language model*"', "LLM*", '"generative AI"', "GenAI"],
    B=["universit*", "campus", '"higher education"'],
    H=['"on-prem*"', '"self-host*"', '"locally hosted"', '"locally deployed"', '"local deployment"', '"local LLM*"',
       '"university-hosted"', '"in-house"'],
    D=['"total cost of ownership"', '"cost analysis"', '"cost model*"', '"cost management"', '"cost-benefit"',
       '"break-even"', '"cost per student"', '"per student per"', '"cost comparison"', '"economic analysis"',
       '"deployment cost*"', '"infrastructure cost*"'],
    E1=['"open-weight"', '"open-source"'],
    E2=["infrastructure", "GPU*", "deployment"],
    F=['"sovereign AI"', '"AI sovereignty"', '"digital sovereignty"'],
)


def q(t):
    return f'"{t}"' if (" " in t or "-" in t) else t


def grp(terms, f=lambda t: t):
    return "(" + " OR ".join(f(t) for t in terms) + ")"


def build(blocks):
    a, b, h, d, e1, e2, f = (blocks[k] for k in ("A", "B", "H", "D", "E1", "E2", "F"))
    topic = "(" + " OR ".join([h[1:-1], d[1:-1], f"({e1} AND {e2})", f[1:-1]]) + ")"
    return f"{a} AND {b} AND {topic}"


def generic():
    return build({k: grp(v) for k, v in W.items()})


def scopus():
    """Scopus does not expand a wildcard after a hyphen inside quotes ("on-prem*", "self-host*"):
    its first run matched no record through them. Write those forms out, as for OpenAlex."""
    w = dict(W)
    w["H"] = ['"on-prem"', '"on-premise"', '"on-premises"', '"self-hosted"', '"self-hosting"'] + \
        [t for t in W["H"] if t not in ('"on-prem*"', '"self-host*"')]
    return build({k: grp(v) for k, v in w.items()})


def openalex_query():
    return build({k: grp(v, q) for k, v in dict(A=A, B=B, H=H, D=D, E1=E1, E2=E2, F=F).items()})


def arxiv_query():
    # title or abstract
    f = lambda t: f'(ti:{q(t)} OR abs:{q(t)})'
    return build({k: grp(v, f) for k, v in dict(A=A, B=B, H=H, D=D, E1=E1, E2=E2, F=F).items()})


def get(u, binary=False):
    err = None
    for k in range(4):
        try:
            b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "literature-search-script"}), timeout=120).read()
            return b if binary else json.loads(b)
        except Exception as e:
            err = e
            time.sleep(5 * (k + 1))
    raise RuntimeError(f"failed: {err}")


def run_openalex(out):
    qs = openalex_query()
    # page numbers, not cursors: cursor paging needs an API key, pages reach 10,000 results
    recs, page, meta, cur = [], 1, None, True
    while cur:
        u = "https://api.openalex.org/works?" + urllib.parse.urlencode({
            "filter": f"title_and_abstract.search:{qs},from_publication_date:2023-01-01",
            "per-page": 200, "page": page, "sort": "publication_date:desc",
            "select": "id,doi,title,publication_date,publication_year,type,abstract_inverted_index,primary_location,ids"})
        d = get(u)
        meta = meta or d["meta"]
        if not d.get("results"):
            break
        for w in d["results"]:
            inv = w.get("abstract_inverted_index") or {}
            w["abstract"] = " ".join(t for _, t in sorted((p, t) for t, ps in inv.items() for p in ps))
            w.pop("abstract_inverted_index", None)
            src = ((w.get("primary_location") or {}).get("source") or {})
            w["venue"] = src.get("display_name")
            w.pop("primary_location", None)
            recs.append(w)
        page += 1
        cur = len(recs) < meta["count"]
        time.sleep(1)
    json.dump(dict(query=qs, count=meta["count"], oql=meta.get("x_query", {}).get("oql"), records=recs),
              open(os.path.join(out, "openalex.json"), "w"), ensure_ascii=False, indent=1)
    print("OpenAlex: count", meta["count"], "read", len(recs))
    print("  parsed as:", (meta.get("x_query") or {}).get("oql", "")[:3000])


def run_arxiv(out):
    qs = f"({arxiv_query()}) AND submittedDate:[202301010000 TO 202612312359]"
    ns = {"a": "http://www.w3.org/2005/Atom", "o": "http://a9.com/-/spec/opensearch/1.1/"}
    recs, start, total = [], 0, None
    while True:
        u = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
            {"search_query": qs, "start": start, "max_results": 500, "sortBy": "submittedDate", "sortOrder": "descending"})
        root = ET.fromstring(get(u, binary=True))
        total = int(root.findtext("o:totalResults", namespaces=ns))
        es = root.findall("a:entry", ns)
        for e in es:
            recs.append(dict(id=e.findtext("a:id", namespaces=ns), title=" ".join(e.findtext("a:title", namespaces=ns).split()),
                             published=e.findtext("a:published", namespaces=ns),
                             abstract=" ".join(e.findtext("a:summary", namespaces=ns).split()),
                             doi=e.findtext("{http://arxiv.org/schemas/atom}doi", namespaces=ns),
                             journal_ref=e.findtext("{http://arxiv.org/schemas/atom}journal_ref", namespaces=ns)))
        start += len(es)
        if not es or start >= total:
            break
        time.sleep(3.5)
    json.dump(dict(query=qs, count=total, records=recs), open(os.path.join(out, "arxiv.json"), "w"), ensure_ascii=False, indent=1)
    print("arXiv: count", total, "read", len(recs))


if __name__ == "__main__":
    out = sys.argv[1]
    if len(sys.argv) > 2 and sys.argv[2] == "print":
        g = generic()
        print("GENERIC / Scopus inner:\n", g, "\n")
        print("Scopus:\nTITLE-ABS-KEY(" + scopus() + ") AND PUBYEAR > 2022\n")
        print("WoS:\nTS=(" + g + ") AND PY=(2023-2027)\n")
        print("operators in WoS query:", len(re.findall(r"\b(AND|OR|NOT)\b", g)), "\n")
        print("OpenAlex:\n", openalex_query(), "\n")
        print("arXiv:\n", arxiv_query()[:600], "...  length", len(arxiv_query()))
        sys.exit()
    os.makedirs(out, exist_ok=True)
    run_openalex(out)
    run_arxiv(out)
