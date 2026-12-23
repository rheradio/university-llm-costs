# University LLM cost model: data and code

Data, cost model, simulation and figure programs of the article *Estimating the Cost per Student of Running
Open-Weight Language Models on University Hardware* (submitted to *Education and Information Technologies*).

**User manual:** [user_manual.pdf](user_manual.pdf) explains how to install the tool, estimate the costs of your own
university, adapt the inputs and read the results.

## Contents

| Folder or file | What it holds |
|---|---|
| `data/` | Inputs of the cost model with their sources (`cost_inputs.csv`), the 32 university services (`cases.csv`), server contracts, speed curves, the chat log that the simulation replays, operating data of two services, tokens per page |
| `model/` | The cost model (`cost_model.py`), the simulation of the busiest week (`simulate_load.py`) and their tests |
| `review/` | The review of university services: query scripts, the records that each database returned (`raw/`), merge, screening decisions (`records.csv`), PRISMA counts and diagram |
| `manuscript/figures/` | Programs and data of the eight figures |
| `queries.txt` | The search query for each database, the screening criteria and the history of the search |

## Reproduce the results

The cost model, the simulation and their tests need only Python 3.10 or later, without extra packages.

```
python3 model/test_cost_model.py        # checks against published figures and hand calculations
python3 model/test_simulate_load.py     # checks of the simulation (about a minute)
python3 model/cost_model.py             # the tables of the article
python3 model/simulate_load.py          # students per copy and peak factors (a few minutes)
python3 model/simulate_load.py zones    # universities in other time zones that share a server
cd manuscript/figures && python3 make_data.py && Rscript figures.R   # Figures 5-8 (R with ggplot2 and patchwork, and Ghostscript)
pdflatex Fig1.tex && pdflatex Fig2.tex && pdflatex Fig4.tex  # Figures 1, 2 and 4; Figure 3 comes from review/ (see review/README.md)
```

## Estimate the costs of your own university

```
python3 model/cost_model.py estimate 45000 tutor   # enrolled students; use: light, course, tutor, textbook or coding
python3 model/cost_model.py estimate 45000 tutor --inputs my_inputs.csv   # with your own copy of the inputs
```

It prints what each option would cost per year and per student, the GPUs to buy, how busy they would be, and from
how many students own hardware would cost less than the same model from a provider. It uses the central values of
`data/cost_inputs.csv`. To adapt the estimate, copy that file, change the column `central` of the copy and pass it with `--inputs`: for example the price per GPU, the
yearly cost of one person, the price of electricity, the share of active students or the tokens per student. Each
row gives the source of its value. The [user manual](user_manual.pdf) explains each step.

## Other scripts

Two helper scripts need more software: `model/tokens_per_page.py` (tiktoken, a LaTeX installation and internet
access) and `model/time_embeddings.py` (NumPy and PyTorch).

## What is not included

- The full texts of the reviewed documents (copyright), and the abstracts, keywords and authors of the records of
  Scopus and Web of Science (licence). `review/raw/scopus.csv` and `review/raw/wos.csv` list those records with
  their identifiers, titles and sources; the query in `queries.txt` reproduces the full exports, and
  `review/README.md` explains how to rebuild the merged records.
- `review/merged.json`, because it contains abstracts from Scopus and Web of Science. `review/records.csv`
  lists every record with the stage it reached, without abstracts.

## Licences and sources

- Code: MIT licence (`LICENSE`).
- Data compiled for this study: CC BY 4.0 (`LICENSE-DATA.md`).
- Third-party data keep their own licences and must be credited:
  - `data/chat_log.csv`: two weeks of the BurstGPT traces (Wang et al., 2025, KDD), CC BY 4.0.
  - `data/speed_curves.csv`: InferenceX benchmark results (SemiAnalysis), Apache 2.0.
  - `data/mlperf.csv`: results of MLPerf Inference v5.1 (MLCommons). Our ratios are not verified by MLCommons
    Association. The MLPerf name and logo are registered and unregistered trademarks of MLCommons Association in
    the United States and other countries. All rights reserved. Unauthorized use strictly prohibited.
    See www.mlcommons.org for more information.
  - `data/server_contracts.csv`: contract award notices of Tenders Electronic Daily (European Union).
  - `data/nrp_hourly.csv`: hourly figures per model from the public status page of the National Research Platform.
  - `review/raw/`: metadata from OpenAlex (CC0) and arXiv (CC0), and lists of the records that Scopus (Elsevier) and
    Web of Science (Clarivate) returned, limited to identifiers, titles, years, sources and document types.
- Every figure in `data/cost_inputs.csv` and `data/cases.csv` gives its source and the date on which it was read.

## Funding

The authors gratefully acknowledge the financial support provided by the National Agency for Research and
Development (ANID), Chile, through FONDECYT Regular Project No. 1261077.
