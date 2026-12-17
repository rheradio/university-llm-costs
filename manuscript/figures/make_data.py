#!/usr/bin/env python3
"""Write the data files of the figures from the calculator, the chat log and the NRP data.

    cd manuscript/figures && python3 make_data.py && Rscript figures.R
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "model"))
import cost_model as cm  # noqa: E402

INPUTS = cm.load_inputs()
V = cm.central(INPUTS)
NAMES = {
    "min_fte": "Minimum staff ({:g} to {:g} people)", "fte_cost": "Cost of one person (€{:.0f} to {:.0f} thousand)",
    "spare_copies": "Spare copies ({:.0f} to {:.0f})", "overhead": "Administration ({:.0%} to {:.0%})",
    "lifetime_years": "Years of use ({:.0f} to {:.0f})", "h100.price": "Price per GPU (€{:.0f} to {:.0f} thousand)",
    "b200.price": "Price per GPU (€{:.0f} to {:.0f} thousand)", "active_share": "Active students ({:.0%} to {:.0%})",
    "peak_factor": "Peak factor ({:g} to {:g})", "efficiency": "Real speed ({:.0%} to {:.0%} of benchmark)",
    "gpus_per_fte": "GPUs per person ({:.0f} to {:.0f})",
}


def write(name, head, rows):
    with open(HERE / name, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(head)
        writer.writerows([f"{x:.5g}" if isinstance(x, float) else x for x in row] for row in rows)


def cost_by_size():
    options = {"own": "own-medium", "provider": "api-medium", "shared": "shared", "commercial": "api-sol", "licence": "licence"}
    sizes = [round(1000 * 500 ** (i / 250)) for i in range(251)]
    write("cost_by_size.csv", ["students", *options],
          [[n, *(cm.yearly_cost(o, V, "course", n) / n for o in options.values())] for n in sizes])


def week():
    chat, research = [0] * 168, defaultdict(float)
    with open(cm.DATA / "chat_log.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["log"] == "1":
                chat[int(r["second"]) // 3600] += 1
    with open(cm.DATA / "nrp_hourly.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            research[r["hour"]] += float(r["output_tokens_per_s"] or 0)
    research = [research[h] for h in sorted(research)[-168:]]  # the last seven complete days
    write("week.csv", ["hour", "chat", "research"],
          [[h + 0.5, c / mean(chat), r / mean(research)] for h, (c, r) in enumerate(zip(chat, research))])


def use():
    rows = []
    for model, api in (("medium", "api-medium"), ("large", "api-large")):
        setup = cm.SETUPS[model]
        for row, name in enumerate(("course", "tutor", "textbook", "coding")):
            gpus = cm.gpus_needed(V, setup, name, 200_000)
            rows.append([model, name, 4 - row, *(100 * cm.share_used(V, setup, name, n) for n in (30_000, 200_000)),
                         100 * cm.break_even_use(V, setup, api, name, gpus), gpus])
    for model in ("medium", "large"):
        write(f"use_{model}.csv", ["use", "row", "students30000", "students200000", "needed", "gpus"], [r[1:] for r in rows if r[0] == model])


def sensitivity():
    for name, setup, use, students in (("small", "medium-h100", "course", 30_000), ("large", "large", "tutor", 200_000)):
        rows = [r for r in cm.sensitivity(setup, INPUTS, use, students) if r[0] in NAMES][:6]
        middle = cm.yearly_cost(setup, V, use, students) / students
        table = []
        for i, (key, lo, hi, at_low, at_high) in enumerate(rows):
            unit = 1000 if "thousand" in NAMES[key] else 1
            table.append([6 - i, NAMES[key].format(lo / unit, hi / unit), middle, at_low, at_high])
        write(f"sensitivity_{name}.csv", ["row", "label", "middle", "low", "high"], table)


if __name__ == "__main__":
    cost_by_size()
    week()
    use()
    sensitivity()
