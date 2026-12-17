#!/usr/bin/env python3
"""Save public operating data of the language models of the National Research Platform (USA).

The page https://nrp.ai/llm-status keeps only seven days. The paper uses one week, 9 to 16 December 2026,
so there is no need to run this again. To add another week:

    python3 data/collect_nrp.py

Each run takes up to ten minutes, adds hourly means per model to data/nrp_hourly.csv and prints a summary
of the whole file.
It only reads figures per model. Nothing in them refers to individual users.
"""
import csv
import json
import time
import urllib.request
from collections import defaultdict
from pathlib import Path
from statistics import mean

API = "https://portal.nrp.ai/api/llm/status/"
OUT = Path(__file__).resolve().parent / "nrp_hourly.csv"
METRICS = {
    "generation_tokens_rate": "output_tokens_per_s",
    "num_requests_running": "requests_running",
    "num_requests_waiting": "requests_waiting",
    "gpu_count": "gpus",
    "gpu_utilization": "gpu_utilization_pct",
    "kv_cache_usage_perc": "kv_cache_share",
    "latency_p50": "latency_p50_s",
    "latency_p99": "latency_p99_s",
}
FIELDS = ["hour", "service", "model", "samples", *METRICS.values(), "gpu_types"]


def get(path):
    time.sleep(1)  # one request per second at most
    request = urllib.request.Request(API + path, headers={"User-Agent": "llm-status-research-script"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def hourly_rows(service):
    """One row per hour, from points taken every 15 minutes."""
    values = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))  # hour, metric, GPU type
    for metric in METRICS:
        for series in get(f"metrics?id={service['id']}&metric={metric}&range=7d"):
            for p in series["points"]:
                if p["value"] is not None:
                    values[p["timestamp"][:13]][metric][series.get("label") or ""].append(p["value"])
    for hour, metrics in values.items():
        row = {"hour": hour + ":00Z", "service": service["container"], "model": service["model_name"],
               "samples": len(metrics["generation_tokens_rate"].get("", ())),
               "gpu_types": " + ".join(sorted(metrics["gpu_count"]))}
        for metric, name in METRICS.items():
            per_type = [mean(v) for v in metrics[metric].values()]
            if per_type:
                row[name] = f"{sum(per_type) if metric == 'gpu_count' else mean(per_type):.4g}"
        yield row


def summary(rows):
    """Print the mean and the busiest hours of all models together."""
    output, gpus = defaultdict(float), defaultdict(float)
    for r in rows:
        output[r["hour"]] += float(r["output_tokens_per_s"] or 0)
        gpus[r["hour"]] += float(r["gpus"] or 0)
    hours = sorted(output)
    ranked, average = sorted(output.values()), mean(output.values())
    print(f"{len(hours)} hours, {hours[0]} to {hours[-1]}; {len({r['service'] for r in rows})} services")
    print(f"Output: {average:,.0f} tokens per second on {mean(gpus.values()):.0f} GPUs")
    print(f"Busiest 1% of hours: {ranked[int(0.99 * len(ranked))] / average:.1f} times the mean")


def main():
    saved = {}
    if OUT.exists():
        with open(OUT, encoding="utf-8", newline="") as f:
            saved = {(r["hour"], r["service"]): r for r in csv.DictReader(f)}
    for service in get("overview"):
        if service["status"] == "archived":
            continue
        for row in hourly_rows(service):
            key = row["hour"], row["service"]
            if key not in saved or row["samples"] >= int(saved[key]["samples"]):  # keep the more complete hour
                saved[key] = {k: row.get(k, "") for k in FIELDS}
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(saved[key] for key in sorted(saved))
    summary(list(saved.values()))


if __name__ == "__main__":
    main()
