#!/usr/bin/env python3
"""Yearly cost of a university LLM service: own hardware, shared service, API or licence.

Every input comes from data/cost_inputs.csv, with a low, central and high value and its source.
Results are in euros without VAT. Run it to print the result tables in Markdown:

    python3 model/cost_model.py

or to estimate the costs of one university, with the central values of data/cost_inputs.csv
(replace them with your own figures to adapt the estimate):

    python3 model/cost_model.py estimate 45000 tutor     # students; use: light, course, tutor, textbook or coding
    python3 model/cost_model.py estimate 45000 tutor --inputs my_inputs.csv     # with your own copy of the inputs
    python3 model/cost_model.py --inputs my_inputs.csv                           # all the tables, with your inputs
"""
import csv
import math
import random
import sys
from collections import namedtuple
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
HOURS_PER_YEAR = 365 * 24
SECONDS_PER_MONTH = HOURS_PER_YEAR * 3600 / 12

Setup = namedtuple("Setup", "label model gpu gpus_per_copy gpus_per_server")
SETUPS = {
    "small": Setup("Own hardware, small model (Qwen 3.6 35B on H100)", "qwen3.6-35b", "h100", 1, 4),
    "medium": Setup("Own hardware, medium model (gpt-oss-120b on B200)", "gpt-oss-120b", "b200", 1, 8),
    "medium-h100": Setup("Own hardware, medium model (gpt-oss-120b on H100)", "gpt-oss-120b", "h100", 2, 4),
    "large": Setup("Own hardware, large model (GLM-5.1 on B200, 4-bit)", "glm-5.1", "b200", 4, 8),
    "large-h200": Setup("Own hardware, large model (GLM-5.1 on H200, 8-bit)", "glm-5.1", "h200", 8, 8),
}
CHEAPEST = {  # the cheaper of the servers that can run the same model
    "own-small": ("Own hardware, small model", ("small",)),
    "own-medium": ("Own hardware, medium model", ("medium", "medium-h100")),
    "own-large": ("Own hardware, large model", ("large", "large-h200")),
}
APIS = {
    "api-medium": ("API, same medium open model, hosted in Europe (gpt-oss-120b)", "gpt-oss-120b"),
    "api-large": ("API, same large open model (GLM-5.1)", "glm-5.1"),
    "api-luna": ("API, low-cost commercial model (GPT-6 Luna)", "gpt-6-luna"),
    "api-sol": ("API, stronger commercial model (GPT-6.2 Sol)", "gpt-6.2-sol"),
}
USES = {
    "light": "Light chat",
    "course": "Course assistant",
    "tutor": "Intensive tutor",
    "textbook": "Tutor with material",
    "coding": "Coding agent",
}
LONG_CONTEXT = ("textbook", "coding")  # requests far longer than the 8,000 tokens of the speed tests
SAME_MODEL_AS_A_SERVICE = {"own-small": "shared", "own-medium": "api-medium", "own-large": "api-large"}
# GWDG yearly plans (users, EUR): https://gwdg.de/pdf/ChatAI/ChatAI_2026-09-30_slides_martin.pdf
PLANS = [(30, 1000), (100, 2000), (300, 3750), (1000, 7500),
         (3000, 15000), (10000, 30000), (30000, 60000), (60000, 100000)]
PLAN_BONUS = 1.2  # a plan of 60,000 EUR includes use worth 72,000 EUR
GWDG_RATES = {"h100": 0.0007408, "h200": 0.0008847, "b200": 0.0013898}  # full cost, EUR per GPU-second
# GWDG plan for all German universities, 2025: 72 servers with 4 GPUs and 72 with 16 (pages 5 and 6)
# https://web.archive.org/web/20251011012808/https://kisski.gwdg.de/dok/grundversorgung.pdf
NATIONAL_PLAN = {"users": 3_600_000, "gpus": 72 * 4 + 72 * 16, "cost": 4_800_000}
# Busiest day of the French federation ILaaS, January to May 2026: input and output tokens (slide 23)
FRANCE_BUSIEST_DAY = (834e6, 45e6)
# University of Idaho: tokens of any kind in 17 days of March 2026 (Sheneman 2026)
IDAHO = (872_997_430, 17)


def load_inputs(path=DATA / "cost_inputs.csv"):
    """Return {key: (low, central, high)}; inputs without a range repeat the central value."""
    with open(path, encoding="utf-8") as f:
        return {r["key"]: tuple(float(r[c] or r["central"]) for c in ("low", "central", "high"))
                for r in csv.DictReader(f)}


def france_mean_day(path=DATA / "ilaas_daily.csv"):
    """Mean input and output tokens per day of 88 French institutions, read from a chart."""
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return tuple(sum(float(r[c]) for r in rows) / len(rows) for c in ("input_tokens", "output_tokens"))


def central(inputs):
    return {k: v[1] for k, v in inputs.items()}


def least_favourable(inputs):
    """Central values, but with every input that affects the number of GPUs at its worst."""
    worst = {k: inputs[k][2] for k in ("active_share", "peak_factor", "cached_cost", "spare_copies")}
    return {**central(inputs), **worst, **{k: inputs[k][0] for k in ("efficiency", "long_context")}}


def fit_speed(speed_1k1k, speed_8k1k):
    """GPU-seconds per input and per output token, from total tokens/s per GPU at two request shapes."""
    short, long = 2048 / speed_1k1k, 9216 / speed_8k1k
    per_input = (long - short) / 7168
    return per_input, short / 1024 - per_input


def gpu_time(v, setup, fresh, cached, output, long_context=False):
    """GPU-seconds needed to process a number of tokens."""
    key = f"{setup.model}.{setup.gpu}."
    if key + "input_s" in v:  # times from daily operation need no correction
        per_input, per_output, efficiency = v[key + "input_s"], v[key + "output_s"], 1
    else:
        per_input, per_output = fit_speed(v[key + "1k1k"], v[key + "8k1k"])
        efficiency = v["efficiency"]
    if long_context:
        efficiency *= v["long_context"]
    return (per_input * (fresh + v["cached_cost"] * cached) + per_output * output) / efficiency


def gpu_seconds(v, setup, use):
    """GPU time that one active student needs per month."""
    return gpu_time(v, setup, *(v[f"{use}.{kind}"] for kind in ("fresh", "cached", "output")), use in LONG_CONTEXT)


def gpus_busy(v, setup, use, students):
    """GPUs working on average over the month."""
    return gpu_seconds(v, setup, use) * students * v["active_share"] / SECONDS_PER_MONTH


def gpus_needed(v, setup, use, students):
    """GPUs to buy: enough copies for the busiest minutes, plus spares, in whole servers."""
    peak = gpus_busy(v, setup, use, students) * v["peak_factor"]
    copies = max(1, math.ceil(peak / setup.gpus_per_copy)) + round(v["spare_copies"])
    return math.ceil(copies * setup.gpus_per_copy / setup.gpus_per_server) * setup.gpus_per_server


def share_used(v, setup, use, students):
    """Share of the full speed of the GPUs to buy that is in use, on average over the year."""
    return gpus_busy(v, setup, use, students) * v["active_months"] / 12 / gpus_needed(v, setup, use, students)


def most_used(v, setup, gpus):
    """The same share when the copies that are not spare have all the students that they can serve on time."""
    copies = gpus // setup.gpus_per_copy
    return (copies - round(v["spare_copies"])) / copies / v["peak_factor"] * v["active_months"] / 12


def national_plan_gpus(v, setup, requests_per_day):
    """GPUs that this model gives for the users of the GWDG plan.

    The course profile, 252,000 tokens a month, is taken as one request of 8,400 tokens a day.
    KI:connect reports from 4,800 to 11,000 tokens per request.
    """
    use = {f"course.{k}": v[f"course.{k}"] * requests_per_day for k in ("fresh", "cached", "output")}
    return gpus_needed({**v, **use, "active_share": 1}, setup, "course", NATIONAL_PLAN["users"])


def hardware_cost(v, gpu, gpus):
    """Yearly cost of a number of GPUs, by type of expense."""
    hardware = gpus * v[gpu + ".price"] / v["lifetime_years"]
    kwh = gpus * v[gpu + ".kw"] * v["load_factor"] * v["pue"] * HOURS_PER_YEAR
    parts = {
        "hardware": hardware,
        "maintenance": hardware * v["maintenance"],
        "energy": kwh * v["electricity"],
        "staff": max(v["min_fte"], gpus / v["gpus_per_fte"]) * v["fte_cost"],
    }
    parts["overhead"] = sum(parts.values()) * v["overhead"] / (1 - v["overhead"])
    return parts


def token_bill(fresh, cached, output, prices):
    """Price of a number of tokens; prices are per million new input, cached input and output tokens."""
    return (fresh * prices[0] + cached * prices[1] + output * prices[2]) / 1e6


def plan_price(users):
    """Yearly price of the GWDG plan for a number of users; above 60,000, in proportion (assumption)."""
    for limit, price in PLANS:
        if users <= limit:
            return price
    return PLANS[-1][1] * users / PLANS[-1][0]


def yearly_cost(option, v, use, students):
    """Total yearly cost in euros of one option."""
    if option in SETUPS:
        setup = SETUPS[option]
        return sum(hardware_cost(v, setup.gpu, gpus_needed(v, setup, use, students)).values())
    if option in CHEAPEST:
        return min(yearly_cost(s, v, use, students) for s in CHEAPEST[option][1])
    tokens = [v[f"{use}.{kind}"] * students * v["active_share"] * v["active_months"]
              for kind in ("fresh", "cached", "output")]
    if option in APIS:
        prices = [v[f"{APIS[option][1]}.{kind}"] for kind in ("input", "cached", "output")]
        service = token_bill(*tokens, prices) / v["usd_per_eur"]
    elif option == "shared":  # the plan, or more if the use exceeds the budget that it includes
        used = token_bill(*tokens, (v["gwdg.input"], v["gwdg.input"], v["gwdg.output"]))
        service = max(plan_price(students), used / PLAN_BONUS)
    elif option == "licence":
        service = v["licence"] * students / v["usd_per_eur"]
    else:
        raise ValueError(option)
    return (service + v["remote_fte"] * v["fte_cost"]) / (1 - v["overhead"])


def random_inputs(inputs, draws=4000, seed=1):
    """Other values of the uncertain inputs: each one is chosen at random within its range, most often near the central one."""
    rng = random.Random(seed)
    for _ in range(draws):
        yield {k: rng.triangular(lo, hi, mid) if hi > lo else mid for k, (lo, mid, hi) in inputs.items()}


def simulate(option, inputs, use, students):
    """5th and 95th percentile of the cost per student when all uncertain inputs vary at once."""
    costs = sorted(yearly_cost(option, v, use, students) / students for v in random_inputs(inputs))
    return costs[int(0.05 * len(costs))], costs[int(0.95 * len(costs))]


def share_cheaper(own, other, inputs, use, students):
    """Share of the calculations with those values in which `own` costs no more than `other`."""
    cases = [yearly_cost(own, v, use, students) <= yearly_cost(other, v, use, students) for v in random_inputs(inputs)]
    return sum(cases) / len(cases)


def sensitivity(option, inputs, use, students):
    """Cost per student with each input at its low and high value, most influential first."""
    rows = []
    for key, (lo, _, hi) in inputs.items():
        if hi > lo:
            ends = [yearly_cost(option, {**central(inputs), key: x}, use, students) / students for x in (lo, hi)]
            if ends[0] != ends[1]:
                rows.append((key, lo, hi, *ends))
    return sorted(rows, key=lambda r: -abs(r[4] - r[3]))


def break_even(own, other, v, use, sizes=range(1000, 500001, 1000)):
    """Smallest number of students from which `own` stays cheaper than `other`; None if it never does."""
    start = None
    for n in sizes:
        if yearly_cost(own, v, use, n) <= yearly_cost(other, v, use, n):
            start = start or n
        else:
            start = None
    return start


def break_even_use(v, setup, api, use, gpus):
    """Share of their full speed, on average over the year, that own GPUs must use to cost the same as an API."""
    student_months = gpus * 12 * SECONDS_PER_MONTH / gpu_seconds(v, setup, use)  # served at full speed all year
    students = student_months / v["active_share"] / v["active_months"]
    fixed, full = yearly_cost(api, v, use, 0), yearly_cost(api, v, use, students)
    return (sum(hardware_cost(v, setup.gpu, gpus).values()) - fixed) / (full - fixed)


def scenarios(inputs):
    """Other assumptions about the points that a reader may doubt: {name: values}."""
    v = central(inputs)
    prices = [f"{model}.{kind}" for model in ("gpt-oss-120b", "glm-5.1") for kind in ("input", "cached", "output")]
    return {
        "Central values": v,
        "Own hardware at full benchmark speed": {**v, "efficiency": inputs["efficiency"][2]},
        "Provider three times more expensive": {**v, **{k: 3 * v[k] for k in prices}},
        "One person in both options": {**v, "remote_fte": v["min_fte"]},
        "Five times more output tokens": {**v, **{f"{u}.output": 5 * v[f"{u}.output"] for u in USES}},
        "Repeated text 90% cheaper at the provider": {**v, **{f"{m}.cached": v[f"{m}.input"] / 10 for m in ("gpt-oss-120b", "glm-5.1")}},
    }


def tokens_to_match(v, setup, api, use, gpus):
    """Tokens per day at which own GPUs cost the same as an API for the same model."""
    tokens = sum(v[f"{use}.{kind}"] for kind in ("fresh", "cached", "output"))
    at_full_speed = gpus * 86400 / gpu_seconds(v, setup, use) * tokens
    return break_even_use(v, setup, api, use, gpus) * at_full_speed


def bill_per_year(v, model, tokens_in, tokens_out, days=1):
    """Price in euros of a year of tokens, from the use measured in some days. Cached tokens are not known."""
    prices = [v[f"{model}.{kind}"] for kind in ("input", "cached", "output")]
    return token_bill(tokens_in, 0, tokens_out, prices) / v["usd_per_eur"] * 365 / days


def label(option):
    names = {"shared": "Shared service, same small model (GWDG price list)", "licence": "Campus licence (California State price)",
             **{k: s.label for k, s in SETUPS.items()}, **{k: x[0] for k, x in {**CHEAPEST, **APIS}.items()}}
    return names[option]


def euros(x):
    return f"{x:,.0f}" if x >= 100 else f"{x:.1f}" if x >= 10 else f"{x:.2f}"


def table(head, rows):
    print("| " + " | ".join(head) + " |\n|" + "---|" * len(head))
    for r in rows:
        print("| " + " | ".join(str(c) for c in r) + " |")
    print()


def main(path=None):
    inputs = load_inputs(Path(path)) if path else load_inputs()
    v, worst = central(inputs), least_favourable(inputs)
    sizes = (5000, 30000, 200000)

    print("## 1. Cost per enrolled student per year (EUR), course assistant\n")
    table(["Option", *(f"{n:,} students" for n in sizes)],
          [[label(o), *("{} ({}-{})".format(euros(yearly_cost(o, v, "course", n) / n),
                                            *map(euros, simulate(o, inputs, "course", n))) for n in sizes)]
           for o in (*SETUPS, "shared", *APIS, "licence")])
    print("In brackets: 5th-95th percentile when all uncertain inputs vary at once.\n")

    print("## 2. Cost per enrolled student per year (EUR) by type of use, 30,000 students\n")
    cols = (*(o for pair in SAME_MODEL_AS_A_SERVICE.items() for o in pair), "api-luna", "api-sol")
    table(["Use", "Tokens per active student per month", *map(label, cols)],
          [[USES[u], f"{sum(v[f'{u}.{k}'] for k in ('fresh', 'cached', 'output')):,.0f}",
            *(euros(yearly_cost(o, v, u, 30000) / 30000) for o in cols)] for u in USES])

    print("## 3. GPUs to buy\n")
    table(["Use", "Setup", *(f"{n:,} students" for n in sizes)],
          [[USES[u], label(s), *(f"{gpus_needed(v, SETUPS[s], u, n)} ({gpus_needed(worst, SETUPS[s], u, n)})"
                                 for n in sizes)] for u in USES for s in ("medium-h100", "medium", "large")])
    print("In brackets: with the least favourable value of every input.\n")

    print("## 4. Share of full speed in use, average over the year\n")
    table(["Use", "Setup", *(f"{n:,} students" for n in sizes)],
          [[USES[u], label(s), *(f"{100 * share_used(v, SETUPS[s], u, n):.1f}%" for n in sizes)]
           for u in USES for s in ("medium-h100", "medium", "large")])

    print("## 5. One server: where the money goes\n")
    rows = []
    for gpu, gpus in (("h100", 4), ("b200", 8)):
        parts = hardware_cost(v, gpu, gpus)
        total = sum(parts.values())
        rows.append([f"{gpus} {gpu.upper()}", euros(gpus * v[gpu + ".price"]), euros(total),
                     *(f"{100 * p / total:.0f}%" for p in parts.values()),
                     euros(gpus * GWDG_RATES[gpu] * HOURS_PER_YEAR * 3600)])
    table(["Server", "Price (EUR)", "EUR per year", "Hardware", "Maintenance", "Energy", "Staff", "Overhead",
           "EUR per year at GWDG's rates"], rows)

    print("## 6. Students needed before own hardware is cheaper\n")
    fast = {**v, "efficiency": inputs["efficiency"][2]}
    table(["Use", "Own hardware", "than the same model as a service", "the same, at benchmark speed", "than GPT-6.2 Sol"],
          [[USES[u], label(own), *(f"{b:,}" if (b := break_even(own, o, x, u)) else "not below 500,000"
                                   for o, x in ((service, v), (service, fast), ("api-sol", v)))]
           for u in USES if u != "light" for own, service in SAME_MODEL_AS_A_SERVICE.items()])

    for i, (s, u, n) in enumerate((("medium-h100", "course", 30000), ("large", "tutor", 200000))):
        print(f"## {7 + i}. What matters most: {label(s)}, {USES[u].lower()}, {n:,} students "
              f"(central {euros(yearly_cost(s, v, u, n) / n)} EUR)\n")
        table(["Input", "Low", "High", "EUR at low", "EUR at high"],
              [[k, f"{lo:g}", f"{hi:g}", euros(a), euros(b)] for k, lo, hi, a, b in sensitivity(s, inputs, u, n)[:8]])

    print("## 9. Check against GWDG: cost per GPU per year in a cluster of 300 (EUR)\n")
    table(["GPU", "This model", "GWDG", "Ratio"],
          [[g.upper(), euros(m := sum(hardware_cost(v, g, 300).values()) / 300),
            euros(w := rate * HOURS_PER_YEAR * 3600), f"{m / w:.2f}"] for g, rate in GWDG_RATES.items()])

    print("## 10. Real use: GPUs that 88 French institutions would keep busy\n")
    days = {"Average day": france_mean_day(), "Busiest day": FRANCE_BUSIEST_DAY}
    table(["Model", *days],
          [[label(s), *("{:.2f} ({:.2f}-{:.2f})".format(*(gpu_time({**v, "efficiency": e}, SETUPS[s], i, 0, o) / 86400
                                                          for e in (v["efficiency"], inputs["efficiency"][2], inputs["efficiency"][0])))
                        for i, o in days.values())] for s in ("medium-h100", "medium", "large-h200", "large")])
    print("In brackets: from benchmark speed to the lowest real speed. They own 8 H200 and share others.\n")

    print("## 11. Check against the GWDG plan for all German universities\n")
    plan, setup = NATIONAL_PLAN, SETUPS["medium-h100"]
    same = {g: sum(hardware_cost(v, g, plan["gpus"]).values()) for g in ("h100", "b200")}
    table(["", "GWDG", "This model"],
          [["GPUs, medium model on H100", f"{plan['gpus']:,}",
            f"{national_plan_gpus(v, setup, 1):,} for 1 request per user and day (use measured by GWDG), "
            f"{national_plan_gpus(v, setup, 10):,} for 10 (use that it expects)"],
           ["EUR per year for 1,440 GPUs", euros(plan["cost"]), f"{euros(same['h100'])} (H100), {euros(same['b200'])} (B200)"]])
    print("The plan names neither the GPU nor the use that its 1,440 GPUs would serve.\n")

    print("## 12. How busy must own GPUs be to cost the same as an API for the same model?\n")
    speeds = [{**v, "efficiency": e} for e in (v["efficiency"], inputs["efficiency"][2], inputs["efficiency"][0])]
    table(["Setup", "GPUs", *(USES[u] for u in USES if u != "light"), "Most that students can use"],
          [[label(s), gpus, *("{:.1f}% ({:.1f}-{:.1f})".format(*(100 * break_even_use(x, SETUPS[s], api, u, gpus) for x in speeds))
                              for u in USES if u != "light"), f"{100 * most_used(v, SETUPS[s], gpus):.1f}%"]
           for s, api in (("medium-h100", "api-medium"), ("medium", "api-medium"), ("large", "api-large"))
           for gpus in (SETUPS[s].gpus_per_server, 40, 200)])
    print("Share of full speed, average over the year. In brackets: from benchmark speed to the lowest real speed.\n")

    print("## 13. Share of the calculations with other values of the uncertain inputs in which own hardware is cheaper\n")
    table(["Use", "Own hardware", "Than", *(f"{n:,} students" for n in sizes)],
          [[USES[u], label(own), label(o), *(f"{100 * share_cheaper(own, o, inputs, u, n):.0f}%" for n in sizes)]
           for u in USES if u != "light" for own, service in SAME_MODEL_AS_A_SERVICE.items() for o in (service, "api-sol")])

    print("## 14. Measured use at the price of a European provider, medium model\n")
    (day_in, day_out), (idaho, days) = france_mean_day(), IDAHO
    table(["Service", "Million tokens per day", "EUR per year"],
          [["88 French institutions, January to May 2026", euros((day_in + day_out) / 1e6),
            euros(bill_per_year(v, "gpt-oss-120b", day_in, day_out))],
           ["University of Idaho, March 2026", f"{idaho / days / 1e6:.0f}",
            "{} (all read) to {} (all written)".format(euros(bill_per_year(v, "gpt-oss-120b", idaho, 0, days)),
                                                       euros(bill_per_year(v, "gpt-oss-120b", 0, idaho, days)))]])

    print("## 15. Million tokens per day at which one server costs the same as that provider\n")
    table(["Server", *(USES[u] for u in USES if u != "light")],
          [[label(s), *(f"{tokens_to_match(v, SETUPS[s], 'api-medium', u, SETUPS[s].gpus_per_server) / 1e6:,.0f}"
                        for u in USES if u != "light")] for s in ("medium-h100", "medium")])

    print("## 16. Students needed before own hardware is cheaper than the same model as a service, with other assumptions\n")
    uses = [u for u in USES if u != "light"]
    table(["Assumption", *(f"{m}, {USES[u].lower()}" for m in ("Medium", "Large") for u in uses)],
          [[name, *(f"{b:,}" if (b := break_even(own, SAME_MODEL_AS_A_SERVICE[own], x, u)) else "not below 500,000"
                    for own in ("own-medium", "own-large") for u in uses)] for name, x in scenarios(inputs).items()])
    rows = []
    for name, x in scenarios(inputs).items():
        rows.append([name, *(euros(yearly_cost(o, x, "course", 30000) / 30000) for o in ("own-medium", "api-medium")),
                     f"{100 * share_used(x, SETUPS['medium-h100'], 'course', 30000):.1f}%"])
    table(["Assumption: course assistant, 30,000 students", "Own hardware, medium model (EUR)", "Same model from the provider (EUR)",
           "Share of full speed in use, 4 H100"], rows)


def estimate(students, use="course", path=None):
    """What each option costs one university, how many GPUs it would buy and how busy they would be."""
    if use not in USES:
        raise SystemExit(f"Unknown use '{use}'. Choose one of: {', '.join(USES)}")
    path = Path(path) if path else DATA / "cost_inputs.csv"
    v = central(load_inputs(path))
    print(f"## {students:,} enrolled students, {USES[use].lower()}, central values of {path.name}\n")
    rows = []
    for o in (*SETUPS, "shared", *APIS, "licence"):
        cost = yearly_cost(o, v, use, students)
        row = [label(o), euros(cost), euros(cost / students)]
        if o in SETUPS:
            s = SETUPS[o]
            g = gpus_needed(v, s, use, students)
            row += [str(g), f"{100 * share_used(v, s, use, students):.1f}%", f"{100 * most_used(v, s, g):.1f}%"]
        else:
            row += ["", "", ""]
        rows.append(row)
    table(["Option", "EUR per year", "EUR per student", "GPUs to buy", "Share of full speed in use", "Most that students can use"], rows)
    for own in ("own-medium", "own-large"):
        other = SAME_MODEL_AS_A_SERVICE[own]
        b = break_even(own, other, v, use)
        print(f"- {CHEAPEST[own][0]} is cheaper than the same model from a provider "
              + (f"from {b:,} students." if b else "at no size up to 500,000 students."))
    print()


if __name__ == "__main__":
    args = sys.argv[1:]
    path = None
    if "--inputs" in args:
        i = args.index("--inputs")
        path = args[i + 1]
        del args[i:i + 2]
    if args[:1] == ["estimate"]:
        if len(args) < 2:
            raise SystemExit("Usage: python3 model/cost_model.py estimate STUDENTS [USE] [--inputs FILE]")
        estimate(int(args[1].replace(",", "")), args[2] if len(args) > 2 else "course", path)
    else:
        main(path)
