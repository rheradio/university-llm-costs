"""Apply the screening decisions, count the PRISMA stages, write the list of records
(no abstracts) and the TikZ flow diagram.

Usage: python -I -B review_prisma.py <merged.json> <records.csv> <counts.json> <figure.tex>
"""
import csv
import json
import re
import sys

merged, out_csv, out_json, out_tex = sys.argv[1:5]
d = json.load(open(merged))
U = d["unique"]

# ---- decisions after the full text (title patterns, each must match records)
SERVICE = {  # report -> service
    r"^Building UniGPT": "Münster", r"^UniGPT Revisited": "Münster", r"^MindRouter": "Idaho",
    r"^Providing On-Prem GenAI Inference Services": "Purdue", r"^Flexible LLM Experimental Infrastructure": "Hagen",
    r"^AI-VERDE: A Gateway": "Arizona", r"^A Gateway for Egalitarian Access to LLM": "Arizona",
    r"^USC AIHub": "South Carolina", r"^UTARI": "Universitas Terbuka", r"^On-Premises Multi-Course RAG Tutoring": "Lethbridge",
    r"^LLMduckt": "Graz", r"^Scaling AI Access Across State Universities": "KI:connect",
    r"^Cost Management for the Use of Generative AI in Higher Education": "KI:connect",
    r"^Chat AI: A Seamless Slurm-Native": "GWDG",
    # new
    r"^Andarax": "UAB", r"^Design and Operation of a Federated GPU Cluster": "DHinfra.at",
    r"^Efficient Deployment of a 685B-Parameter": "LNCC", r"^RAGPulse": "Twen", r"^Ritchy": "RWTH Ritchy",
    r"^Text Lab: Secure NLP": "Bern",
    r"^Centralized provisioning of large language models": "Arizona State", r"^LOCAL LLMS: SAFEGUARDING": "Andorra",
}
COST = [r"^The Retrieval-Augmented Pedagogical Assistant", r"^Optimizing Security, User Experience, and Production Costs",
        r"^Why African Universities Should Prioritize", r"^Latency and Cost of Multi-Agent Intelligent Tutoring",
        r"^Designing Student Access to AI API Keys", r"^Open and Sovereign RAG"]
EXCLUDED_FT = {r"^KÜBİT AI": "prototype", r"^PUENYAI": "prototype", r"^Design and Evaluation of an Open-Source, Locally Deployed": "prototype",
               r"^An AI-Driven Smart Digital Assistant Bot": "prototype", r"^KKU Intelsphere": "does not say how its models run",
               r"^Rapid Development Moving between Public Cloud": "no figures"}
NOT_RETRIEVED = [r"^SOVEREIGN BY DESIGN"]


def match(pats):
    hits = {}
    for p in pats:
        m = [u for u in U if re.search(p, " ".join(u["title"].split()), re.I)]
        hits[p] = m
    return hits


status = {}
for p, us in match(SERVICE).items():
    for u in us:
        status[u["key"]] = ("included", "service: " + SERVICE[p])
for p, us in match(COST).items():
    for u in us:
        status[u["key"]] = ("included", "cost study")
for p, us in match(EXCLUDED_FT).items():
    for u in us:
        status[u["key"]] = ("excluded in full text", EXCLUDED_FT[p])
for p, us in match(NOT_RETRIEVED).items():
    for u in us:
        status[u["key"]] = ("not retrieved", "")
missing = [p for p, us in {**match(SERVICE), **match(COST), **match(EXCLUDED_FT), **match(NOT_RETRIEVED)}.items() if not us]

rows = []
for u in U:
    if u["nondoc"]:
        st = ("removed before screening", "not a document: " + "/".join(u["types"]))
    else:
        st = status.get(u["key"], ("excluded in screening", ""))
    rows.append(dict(key=u["key"], title=" ".join(u["title"].split()), year=u["year"], sources="; ".join(u["srcs"]),
                     doi=u["doi"], arxiv=u["arxiv"], stage=st[0], detail=st[1]))
with open(out_csv, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(sorted(rows, key=lambda r: (r["stage"], r["title"].lower())))

rc = d["raw_counts"]
c = dict(
    stand_in=d["stand_in"],
    openalex=rc["OpenAlex"], arxiv=rc["arXiv"], scopus=rc["Scopus"], wos=rc["WoS"],
    identified=d["n_records"], duplicates=d["n_records"] - len(U),
    nondoc=sum(1 for u in U if u["nondoc"]),
)
c["screened"] = len(U) - c["nondoc"]
c["sought"] = sum(1 for r in rows if r["stage"] in ("included", "excluded in full text", "not retrieved"))
c["excluded_screening"] = c["screened"] - c["sought"]
c["not_retrieved"] = sum(1 for r in rows if r["stage"] == "not retrieved")
c["assessed"] = c["sought"] - c["not_retrieved"]
c["excl_prototype"] = sum(1 for r in rows if r["detail"] == "prototype")
c["excl_how"] = sum(1 for r in rows if r["detail"] == "does not say how its models run")
c["excl_nofigures"] = sum(1 for r in rows if r["detail"] == "no figures")
c["included_reports_db"] = sum(1 for r in rows if r["stage"] == "included")
c["services_db"] = sorted({r["detail"][9:] for r in rows if r["detail"].startswith("service: ")})
c["service_reports_db"] = sum(1 for r in rows if r["detail"].startswith("service: "))
c["cost_db"] = sum(1 for r in rows if r["detail"] == "cost study")
# other methods: documents found on websites, in organisations' pages and in references (Appendix A and the GWDG plan)
c["other_reports"] = 17           # 16 documents on services + the GWDG plan
c["other_services_only"] = 13     # services known only from these documents
c["services_total"] = len(c["services_db"]) + c["other_services_only"]
c["cost_total"] = c["cost_db"] + 1
c["reports_total"] = c["included_reports_db"] + c["other_reports"]
c["missing_patterns"] = missing
json.dump(c, open(out_json, "w"), indent=1, ensure_ascii=False)


def n(x):
    return f"{x:,}"


tex = r"""\documentclass[tikz,border=1pt]{standalone}
\usepackage[T1]{fontenc}
\usepackage[scaled=0.92]{helvet}
\renewcommand{\familydefault}{\sfdefault}
\usetikzlibrary{positioning,arrows.meta,calc}
\definecolor{pblue}{HTML}{4477AA}
\definecolor{pred}{HTML}{EE6677}
\begin{document}
\begin{tikzpicture}[font=\fontsize{7.5}{8.6}\selectfont, node distance=2.5mm and 5mm,
  box/.style={draw=pblue, line width=0.6pt, align=left, inner sep=2.5pt, text width=#1},
  box/.default=50mm,
  arr/.style={-{Latex[length=2mm]}, line width=0.6pt, draw=pblue},
  phase/.style={fill=pblue, text=white, font=\fontsize{7.5}{8.6}\selectfont\bfseries, minimum height=4.5mm, inner sep=1pt, rotate=90}]
% databases
\node[box, minimum height=14mm] (id) {\textbf{Records found in databases (n = IDENT)}\\OpenAlex OA, arXiv AX, Scopus SC,\\Web of Science WS};
\node[box=52mm, minimum height=14mm, right=of id] (rm) {\textbf{Removed before screening}\\Duplicates (n = DUP)\\Not documents: data sets, software,\\proceedings front matter (n = NONDOC)};
\node[box, minimum height=9mm, below=of id] (sc) {\textbf{Records screened}, title and abstract\\(n = SCREEN)};
\node[box=52mm, minimum height=9mm, right=of sc] (exs) {\textbf{Excluded} (n = EXSCR): not higher education, prototype, tool for one course or task, no service or cost estimate};
\node[box, below=of sc] (so) {\textbf{Reports sought in full} (n = SOUGHT)};
\node[box=52mm, right=of so] (nr) {\textbf{Not retrieved} (n = NOTRET)};
\node[box, minimum height=9mm, below=of so] (as) {\textbf{Reports assessed in full} (n = ASSESS)};
\node[box=52mm, minimum height=9mm, right=of as] (exf) {\textbf{Excluded} (n = EXFT): prototype (EXPRO), no figures on hardware, cost or use (EXNOF), does not say how its models run (EXHOW)};
% other methods
\node[box=40mm, minimum height=14mm, right=6mm of rm] (ot) {\textbf{Documents from websites,}\\\textbf{organisations and references}\\(n = OTHER)};
\node[box=40mm, below=of ot.south, anchor=north] (ota) {\textbf{Met the criteria} (n = OTHER)\\Only documents that met them\\were recorded};
% included
\path let \p1=(id.west), \p2=(ot.east) in node[box=\x2-\x1-2*2.5pt-0.6pt, minimum height=9mm, below=4mm of as.south west, anchor=north west] (inc) {\textbf{Included: SERVTOT services and COSTTOT cost studies, in REPTOT documents}\\From databases: SERVDB services (SREPDB reports) and COSTDB cost studies. From other methods: OTHSERV more services and the GWDG plan};
\path let \p1=(id.west), \p2=(ot.east) in node[box=\x2-\x1-2*2.5pt-0.6pt, below=2.5mm of inc.south west, anchor=north west, draw=pred] (crit) {\textbf{Inclusion criteria.} Published from 2023. A service that gives students or staff of a university, a group of universities or a research network access to language models, is in use, says how its models run and gives a figure on hardware, cost or use; or a study that estimates what language models cost a university.};
\draw[arr] (id) -- (rm); \draw[arr] (id) -- (sc); \draw[arr] (sc) -- (exs); \draw[arr] (sc) -- (so);
\draw[arr] (so) -- (nr); \draw[arr] (so) -- (as); \draw[arr] (as) -- (exf); \draw[arr] (as) -- (inc.north -| as);
\draw[arr] (ot) -- (ota); \draw[arr] (ota.south) -- (inc.north -| ota.south);
% phases
\path (id.north west) ++(-3.5mm,0) coordinate (p0);
\path let \p1=(id.north), \p2=(id.south) in node[phase, minimum width=\y1-\y2] at ($(id.west)+(-4.5mm,0)$) {Identification};
\path let \p1=(sc.north), \p2=(as.south) in node[phase, minimum width=\y1-\y2] at ($(sc.north west)!0.5!(as.south west)+(-4.5mm,0)$) {Screening};
\path let \p1=(inc.north), \p2=(inc.south) in node[phase, minimum width=\y1-\y2] at ($(inc.west)+(-4.5mm,0)$) {Included};
\end{tikzpicture}
\end{document}
"""
rep = dict(IDENT=n(c["identified"]), OA=n(c["openalex"]), AX=n(c["arxiv"]), SC=n(c["scopus"]), WS=n(c["wos"]),
           DUP=n(c["duplicates"]), NONDOC=n(c["nondoc"]), SCREEN=n(c["screened"]), EXSCR=n(c["excluded_screening"]),
           SOUGHT=n(c["sought"]), NOTRET=n(c["not_retrieved"]), ASSESS=n(c["assessed"]),
           EXFT=n(c["excl_prototype"] + c["excl_nofigures"] + c["excl_how"]), EXPRO=n(c["excl_prototype"]),
           EXNOF=n(c["excl_nofigures"]), EXHOW=n(c["excl_how"]),
           OTHER=n(c["other_reports"]), SERVTOT=n(c["services_total"]), COSTTOT=n(c["cost_total"]),
           REPTOT=n(c["reports_total"]), SERVDB=n(len(c["services_db"])), SREPDB=n(c["service_reports_db"]),
           COSTDB=n(c["cost_db"]), OTHSERV=n(c["other_services_only"]))
for k in sorted(rep, key=len, reverse=True):
    tex = tex.replace(k, rep[k])
open(out_tex, "w").write(tex)
print(json.dumps({k: v for k, v in c.items() if k != "services_db"}, ensure_ascii=False))
print("services from databases:", c["services_db"])
