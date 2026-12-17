# Review of university services: search, screening and PRISMA diagram

Run from this folder, with Python 3 (no extra packages) and pdfLaTeX.

1. `python single_query.py raw print` prints the query for each database.
   `python single_query.py raw` runs it in OpenAlex and arXiv and saves `raw/openalex.json` and `raw/arxiv.json`.
2. Scopus and Web of Science cannot be queried by script: run the query by hand (see `../queries.txt`)
   and save the plain-text exports as `../related_work/scopus_single.txt` and `../related_work/wos_single.txt`.
   Until both files exist, `review_merge.py` uses the exports of the nine preliminary queries and says so.
3. `python review_merge.py ../related_work raw merged.json` merges the four sources and removes duplicates
   (same DOI, same arXiv identifier, same title, or a preprint and its published version).
4. `python review_prisma.py merged.json records.csv counts.json prisma.tex` applies the decisions
   (listed at the top of the script), counts each stage and writes the diagram;
   `pdflatex prisma.tex` and copy `prisma.pdf` to `../manuscript/figures/Fig2.pdf`.

`records.csv` gives the stage reached by every record. It has no abstracts, because those of
Scopus and Web of Science may not be shared. The raw OpenAlex and arXiv metadata are CC0.
Status (17 December 2026): final. OpenAlex 492, arXiv 110, Scopus 199 and Web of Science 85 records
(Core Collection); 886 in all, 633 after removing duplicates. `merged.json`, `records.csv`, `counts.json`,
`prisma.tex` and Fig. 2 of the manuscript all come from these exports. A first Scopus run ignored the wildcards
after a hyphen ("on-prem*", "self-host*"); the final run writes those forms out (see `../queries.txt`).
Full texts: 36 reports were sought. Nine could not be downloaded; the authors obtained eight of them through
their library, and one (Zell and Ragg 2026, University of Bonn) remains "not retrieved". Decisions are in `review_prisma.py`.

`raw/scopus.csv` and `raw/wos.csv` list the 199 and 85 records that Scopus and Web of Science returned, with their
identifier, DOI, title, year, source and type; `python export_lists.py ../related_work raw` writes them from the exports.
They leave out abstracts, keywords and authors, which the licences of both databases do not let us share. For the same
reason, the exports themselves and `merged.json`, which contains some of those abstracts, are not in the public
repository. To rebuild them, export the query of `../queries.txt` from both databases and run steps 2 and 3.
