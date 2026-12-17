"""How long does an ordinary computer, without a GPU, take to index course material with an open embedding model?

Embeds 64 passages of about 500 tokens in English and in Spanish (from the texts that model/tokens_per_page.py downloads)
with Qwen3-Embedding-0.6B on the processor, in 32-bit floats, and times it, a question and a brute-force search.
Needs torch (CPU build) and sentence-transformers 5 or later; the model (1.2 GB) comes from Hugging Face:

    python3 model/time_embeddings.py <directory with the Wikipedia texts>

On 17 December 2026, on an Intel Core Ultra 7 155H laptop: about 115 tokens per second (data/retrieval_cost.csv).
"""
import pathlib
import sys
import time

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

W = pathlib.Path(sys.argv[1])


def passages(lang, words):
    paras = []
    for f in sorted(W.glob(f"{lang}_*.txt")):
        paras += [p.strip() for p in f.read_text(encoding="utf-8").split("\n") if len(p.strip()) > 200]
    t = " ".join(paras).split()
    return [" ".join(t[i:i + words]) for i in range(0, len(t), words)]


model = SentenceTransformer("Qwen/Qwen3-Embedding-0.6B", device="cpu", model_kwargs={"dtype": torch.float32})
print("default max_seq_length:", model.max_seq_length, flush=True)
model.max_seq_length = 1024
model.encode_document(["warm up"] * 2)
for lang, words in (("en", 384), ("es", 347)):
    docs = passages(lang, words)[:64]
    lens = [len(model.tokenizer(d)["input_ids"]) for d in docs]
    t0 = time.time()
    emb = model.encode_document(docs, batch_size=8, convert_to_numpy=True)
    s = time.time() - t0
    print(f"{lang}: {len(docs)} passages, {sum(lens):,} tokens (mean {np.mean(lens):.0f}, max {max(lens)}), {s:.1f} s, "
          f"{sum(lens) / s:,.0f} tokens per second, vector of {emb.shape[1]} numbers", flush=True)
qs = ["What caused the French Revolution?", "¿Qué papel tiene la clorofila en la fotosíntesis?"] * 5
t0 = time.time()
q = model.encode_query(qs, batch_size=1, convert_to_numpy=True)
print(f"one question: {1000 * (time.time() - t0) / len(qs):.0f} ms", flush=True)
lib = np.random.default_rng(0).standard_normal((100_000, q.shape[1]), dtype=np.float32)
t0 = time.time()
for v in q:
    np.argpartition(-(lib @ v), 10)[:10]
print(f"brute-force search in 100,000 passages: {1000 * (time.time() - t0) / len(q):.0f} ms per question "
      f"({lib.nbytes / 1e6:.0f} MB of vectors)", flush=True)
