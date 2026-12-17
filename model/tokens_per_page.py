"""Tokens per page of text, and pages that fit in the context of each model.

It sets English and Spanish encyclopedia text (five Wikipedia articles on the same topics in each language) in three page
formats with pdfLaTeX, and counts words and tokens with the tokenizer of the medium model (o200k, the same as gpt-oss-120b).
Results: data/tokens_per_page.csv. Needs tiktoken and an Internet connection:

    python3 -m venv /tmp/venv && /tmp/venv/bin/pip install tiktoken
    /tmp/venv/bin/python model/tokens_per_page.py /tmp/pages
"""
import json, re, subprocess, sys, urllib.parse, urllib.request, pathlib
import tiktoken
D = pathlib.Path(sys.argv[1]); W = D / "tex"; W.mkdir(exist_ok=True)
TOPICS = {"en": ["French Revolution", "Photosynthesis", "Immune system", "Roman Empire", "Climate change"],
          "es": ["Revolución francesa", "Fotosíntesis", "Sistema inmunitario", "Imperio romano", "Cambio climático"]}
def fetch(lang, title):
    q = urllib.parse.urlencode({"action": "query", "prop": "extracts", "explaintext": 1, "exsectionformat": "plain",
                                "format": "json", "redirects": 1, "titles": title})
    req = urllib.request.Request(f"https://{lang}.wikipedia.org/w/api.php?{q}", headers={"User-Agent": "research-script"})
    pages = json.load(urllib.request.urlopen(req, timeout=60))["query"]["pages"]
    return next(iter(pages.values())).get("extract", "")
KEEP = set("“”‘’–—…€")
def clean(text):
    paras = [p.strip() for p in text.split("\n")]
    paras = [p for p in paras if len(p) > 200]            # paragraphs of prose only: no headings, lists or captions
    paras = ["".join(c for c in p if ord(c) < 256 or c in KEEP) for p in paras]
    return paras
enc = tiktoken.get_encoding("o200k_base")
FORMATS = {
    "book":  ("11pt", "paperwidth=170mm,paperheight=240mm,margin=20mm", "Textbook page, 17 x 24 cm, 2 cm margins, 11-point"),
    "a4-12": ("12pt", "a4paper,margin=25mm", "A4, 2.5 cm margins, 12-point"),
    "a4-10": ("10pt", "a4paper,margin=25mm", "A4, 2.5 cm margins, 10-point"),
}
def tex_escape(s):
    for a, b in (("\\", r"\textbackslash{}"), ("{", r"\{"), ("}", r"\}"), ("$", r"\$"), ("&", r"\&"), ("%", r"\%"),
                 ("#", r"\#"), ("_", r"\_"), ("^", r"\^{}"), ("~", r"\textasciitilde{}")):
        s = s.replace(a, b)
    return s
results = {}
for lang, titles in TOPICS.items():
    paras = []
    for t in titles:
        raw = fetch(lang, t)
        (D / f"{lang}_{t.replace(' ', '_')}.txt").write_text(raw, encoding="utf-8")
        paras += clean(raw)
    text = "\n\n".join(paras)
    words = len(text.split()); tokens = len(enc.encode(text))
    babel = "english" if lang == "en" else "spanish,es-noshorthands"
    for name, (size, geo, label) in FORMATS.items():
        body = "\n\n".join(tex_escape(p) for p in paras)
        doc = (f"\\documentclass[{size}]{{article}}\\usepackage[T1]{{fontenc}}\\usepackage[utf8]{{inputenc}}\\usepackage{{newtxtext}}"
               f"\\usepackage[{babel}]{{babel}}\\usepackage[{geo}]{{geometry}}\\pagestyle{{empty}}\\sloppy\n\\begin{{document}}\n{body}\n\\end{{document}}\n")
        f = W / f"{lang}-{name}.tex"; f.write_text(doc, encoding="utf-8")
        subprocess.run(["pdflatex", "-interaction=nonstopmode", "-output-directory", str(W), str(f)], capture_output=True)
        info = subprocess.run(["pdfinfo", str(f.with_suffix(".pdf"))], capture_output=True, text=True).stdout
        pages = int(re.search(r"Pages:\s+(\d+)", info).group(1))
        results[(lang, name)] = (label, words, tokens, pages)
print(f"{'lang':5}{'format':54}{'words':>8}{'tokens':>8}{'pages':>6}{'words/p':>9}{'tok/p':>7}{'tok/word':>9}")
for (lang, name), (label, words, tokens, pages) in results.items():
    print(f"{lang:5}{label:54}{words:8,}{tokens:8,}{pages:6}{words/pages:9.0f}{tokens/pages:7.0f}{tokens/words:9.2f}")
