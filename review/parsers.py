"""Parsers for Scopus plain-text and Web of Science tagged exports."""
import re
import unicodedata


def ntitle(t):
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def ndoi(d):
    d = (d or "").strip().lower()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d)
    return d


def parse_scopus(path, q):
    text = open(path, encoding="utf-8-sig").read()
    recs = []
    # every record ends with "SOURCE: Scopus" and an EID line
    parts = re.split(r"\nEID: (2-s2\.0-\d+)\n?", text)
    for k in range(0, len(parts) - 1, 2):
        block, eid = parts[k], parts[k + 1]
        lines = [l for l in block.split("\n")]
        # drop the file header
        while lines and (lines[0].strip() in ("", "Scopus") or lines[0].startswith("EXPORT DATE")):
            lines.pop(0)
        s = next(i for i, l in enumerate(lines) if re.match(r"^\((\d{4})\) ", l))
        year = int(lines[s][1:5])
        title = lines[s - 1].strip()
        fields = {}
        for l in lines:
            m = re.match(r"^(DOI|ABSTRACT|AUTHOR KEYWORDS|INDEX KEYWORDS|DOCUMENT TYPE|PUBLICATION STAGE): (.*)", l)
            if m:
                fields[m.group(1)] = m.group(2).strip()
        abstract = fields.get("ABSTRACT", "")
        if abstract.startswith("[No abstract available]"):
            abstract = ""
        recs.append(dict(db="Scopus", q=q, id=eid, title=title, year=year, authors=lines[0].strip(),
                         source=lines[s].strip(), doi=ndoi(fields.get("DOI")), abstract=abstract,
                         keywords="; ".join(x for x in (fields.get("AUTHOR KEYWORDS"), fields.get("INDEX KEYWORDS")) if x),
                         type=fields.get("DOCUMENT TYPE", ""), stage=fields.get("PUBLICATION STAGE", "")))
    return recs


def parse_wos(path, q):
    text = open(path, encoding="utf-8-sig").read()
    recs = []
    for block in re.split(r"\nER\s*\n", text):
        if "\nPT " not in "\n" + block:
            continue
        tags = {}
        cur = None
        for l in block.split("\n"):
            if re.match(r"^[A-Z][A-Z0-9] ", l):
                cur = l[:2]
                tags.setdefault(cur, []).append(l[3:].strip())
            elif l.startswith("   ") and cur:
                tags[cur][-1] += " " + l.strip()
        g = lambda t: " ".join(tags.get(t, [])).strip()
        recs.append(dict(db="WoS", q=q, id=g("UT"), title=g("TI"), year=int(g("PY") or 0),
                         authors="; ".join(tags.get("AU", [])[:6]), source=g("SO"), doi=ndoi(g("DI")),
                         abstract=g("AB"), keywords="; ".join(x for x in (g("DE"), g("ID")) if x),
                         type=g("DT"), stage=""))
    return recs


