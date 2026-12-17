#!/usr/bin/env python3
"""How many students can one copy of a model serve? A simulation with real traffic that needs no GPU.

It combines three public sources:
- data/chat_log.csv: second and length of 48,157 real questions, from the busiest week of two logs (BurstGPT, CC BY 4.0)
- data/speed_curves.csv: measured speed with 4 to 256 simultaneous requests (InferenceX, Apache 2.0)
- data/cost_inputs.csv: tokens per student and month

It takes about three minutes on a computer with 22 processors:

    python3 model/simulate_load.py
"""
import csv
import random
import sys
from collections import defaultdict, deque, namedtuple
from functools import lru_cache
from heapq import heappop, heappush
from multiprocessing import Pool

import cost_model as cm

WEEK = 7 * 86400
WEEKS_PER_MONTH = 365 / 7 / 12
# An answer is on time with the first token in 3 s and then at most 80 ms per token; 99% must be on time.
# Limits of MLPerf Inference for gpt-oss-120b, server scenario:
# https://github.com/mlcommons/inference_policies/blob/master/inference_rules.adoc
FIRST_TOKEN_S, TOKEN_S, ON_TIME = 3.0, 0.080, 0.99
# Requests in the busiest week / in the mean week, from the complete files BurstGPT_1 (61 days) and BurstGPT_3 (110 days).
# BurstGPT_2 is not used, because 10 of its 60 days are exact copies of other days.
LOGS = {1: ("Steady use", 19262 / 16722), 3: ("Growing use", 28895 / 14749)}
REQUESTS = {"course": 30, "tutor": 195}  # per active student and month; course: assumption, one a day
COPIES = {"medium-h100": "Medium model, 2 H100", "medium": "Medium model, 1 B200", "large": "Large model, 4 B200"}

Server = namedtuple("Server", "read step places")


def load_server(setup, efficiency=1.0, path=cm.DATA / "speed_curves.csv"):
    """Speed of one copy, fitted to the curves measured with 1,024 and 8,192 input tokens.

    read: seconds to read one input token; the answers in progress stop meanwhile.
    step[n]: seconds to write one more token of each of n simultaneous answers.
    places: most simultaneous answers measured on time; further requests wait for a place.
    """
    speed = defaultdict(dict)
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["setup"] == setup and r["output_tokens"] == "1024" and float(r["first_token_median_s"]) <= FIRST_TOKEN_S:
                speed[int(r["simultaneous_requests"])][int(r["input_tokens"])] = float(r["tokens_per_second"])
    seconds = {n: (2048 / s[1024], 9216 / s[8192]) for n, s in sorted(speed.items()) if len(s) == 2}
    read = sum((long - short) / 7168 for short, long in seconds.values()) / len(seconds)
    pace = {n: n * ((short + long) / 2 - 4608 * read) / 1024 for n, (short, long) in seconds.items()}
    known = list(pace)
    step = [pace[known[0]]] * (known[0] + 1)
    for a, b in zip(known, known[1:]):
        step += [pace[a] + (pace[b] - pace[a]) * (n - a) / (b - a) for n in range(a + 1, b + 1)]
    return Server(read / efficiency, [s / efficiency for s in step], known[-1])


def full_speed(server, read, write):
    """Requests per second with every place in use."""
    return 1 / (server.read * read + server.step[server.places] / server.places * write)


def serve(server, requests):
    """Serve requests (second, tokens to read, tokens to write), sorted by time.

    Returns the seconds to the first token and per later token of each request, and the seconds without work.
    """
    waiting, writing = deque(), []  # writing: (step in which the answer ends, request)
    first, later = [0.0] * len(requests), [0.0] * len(requests)
    now = steps = idle = 0.0
    arrived = 0
    while arrived < len(requests) or waiting or writing:
        if not waiting and not writing and requests[arrived][0] > now:
            idle += requests[arrived][0] - now
            now = requests[arrived][0]
        while arrived < len(requests) and requests[arrived][0] <= now:
            waiting.append(arrived)
            arrived += 1
        if waiting and len(writing) < server.places:
            i = waiting.popleft()
            now += server.read * requests[i][1]
            first[i] = now - requests[i][0]
            heappush(writing, (steps + requests[i][2], i))
            continue
        pace = server.step[len(writing)]
        end = now + (writing[0][0] - steps) * pace
        if len(writing) < server.places and arrived < len(requests) and requests[arrived][0] < end:
            steps += (requests[arrived][0] - now) / pace
            now = requests[arrived][0]
        else:
            steps, i = heappop(writing)
            now = end
            later[i] = (now - requests[i][0] - first[i]) / requests[i][2]
    return first, later, idle


def slowest(values, share=ON_TIME):
    """The value that this share of the requests does not exceed."""
    return sorted(values)[min(len(values) - 1, int(share * len(values)))]


def on_time(server, requests):
    first, later, _ = serve(server, requests)
    return slowest(first) <= FIRST_TOKEN_S and slowest(later) <= TOKEN_S


@lru_cache
def load_log(number, path=cm.DATA / "chat_log.csv"):
    with open(path, encoding="utf-8") as f:
        return [(int(r["second"]), int(r["input_tokens"]), int(r["output_tokens"]))
                for r in csv.DictReader(f) if int(r["log"]) == number]


def busy_week(log, requests, read, write, spread=300, vary_input=False, seed=1, zones=(0,)):
    """A week with the rhythm of a real log and any number of requests, of `read` and `write` tokens on average.

    Each request copies the time of a logged one, moved by up to `spread` seconds, and the relative length of its answer.
    With several `zones` (hours ahead of the first university), each request comes from one of them at random, in equal
    shares, and keeps the local rhythm of the log. With one zone, the draws are the same as before.
    """
    rng = random.Random(seed)
    mean_in, mean_out = (sum(r[k] for r in log) / len(log) for k in (1, 2))
    week = []
    for _ in range(round(requests)):
        second = (rng.choice(log)[0] + rng.uniform(-spread, spread)) % WEEK
        if len(zones) > 1:
            second = (second + 3600 * rng.choice(zones)) % WEEK
        _, tokens_in, tokens_out = rng.choice(log)
        week.append((second, read * tokens_in / mean_in if vary_input else read, max(1, round(write * tokens_out / mean_out))))
    return sorted(week)


def tokens_per_request(v, use, requests):
    """Tokens to read and to write; cached tokens count in proportion to the time they take."""
    return (v[use + ".fresh"] + v["cached_cost"] * v[use + ".cached"]) / requests, v[use + ".output"] / requests


def most_students(v, number=1, setup="medium-h100", use="course", efficiency=None, requests=None, **traffic):
    """Students that one copy serves on time in the busiest week (within 2%), and its full speed / their mean use."""
    requests = requests or REQUESTS[use]
    read, write = tokens_per_request(v, use, requests)
    server = load_server(setup, efficiency or v["efficiency"])
    weekly = v["active_share"] * requests / WEEKS_PER_MONTH  # requests per enrolled student in a mean week
    limit = full_speed(server, read, write) * WEEK / weekly  # students whose mean use equals the full speed
    enough, too_many = limit / 40, limit / 3
    while too_many > 1.02 * enough:
        students = (enough * too_many) ** 0.5
        week = busy_week(load_log(number), students * weekly * LOGS[number][1], read, write, **traffic)
        if on_time(server, week):
            enough = students
        else:
            too_many = students
    return enough, limit / enough


def busiest_week(v, students, number=1, setup="medium-h100", use="course"):
    """Requests, share of the time without work, share of full speed in use and slowest first token."""
    read, write = tokens_per_request(v, use, REQUESTS[use])
    server = load_server(setup, v["efficiency"])
    week = busy_week(load_log(number), students * v["active_share"] * REQUESTS[use] / WEEKS_PER_MONTH * LOGS[number][1], read, write)
    first, _, idle = serve(server, week)
    return len(week), idle / WEEK, len(week) / full_speed(server, read, write) / WEEK, slowest(first)


def run(case):
    return most_students(cm.central(cm.load_inputs()), **case)


def main():
    v = cm.central(cm.load_inputs())
    speeds = {v["efficiency"]: "Half of the benchmark speed" if v["efficiency"] == 0.5 else f"{v['efficiency']:g} of the benchmark speed",
              1.0: "Benchmark speed"}
    main_cases = [dict(use=u, setup=s, efficiency=e) for u in REQUESTS for s in COPIES for e in speeds]
    changes = {
        "Main case": {},
        "Whole classes ask within a minute": dict(spread=60),
        "The length of the questions varies as in the log": dict(vary_input=True),
        "Same tokens in 71 requests a month, as in the French federation": dict(requests=71),
        "Same tokens in 23 requests a month, as in KI:connect": dict(requests=23),
    }
    with Pool() as pool:
        cases = [dict(c, number=n) for c in (*main_cases, *changes.values()) for n in LOGS]
        results = iter(pool.map(run, cases, chunksize=1))

    def cells():
        return ["{:,.0f} ({:.1f})".format(students, factor) for students, factor in (next(results) for _ in LOGS)]

    logs = [name for name, _ in LOGS.values()]
    print("## 1. Students that one copy of the model serves on time\n")
    cm.table(["Use", "Copy", "Speed", *logs], [[cm.USES[c["use"]], COPIES[c["setup"]], speeds[c["efficiency"]], *cells()] for c in main_cases])
    print("On time: 99% of the answers in the busiest week start within 3 s and then need at most 80 ms per token.\n"
          "In brackets: full speed / mean use. It is the peak factor of the calculator.\n")

    print("## 2. Course assistant with the medium model on 2 H100, half speed: other assumptions\n")
    cm.table(["Change", *logs], [[name, *cells()] for name in changes])

    print("## 3. The busiest week of that copy\n")
    rows = []
    for number, (name, _) in LOGS.items():
        for students in (5000, 30000, 100000):
            requests, idle, used, first = busiest_week(v, students, number)
            rows.append([name, f"{students:,}", f"{requests:,}", f"{100 * idle:.0f}%", f"{100 * used:.1f}%", f"{first:.2f} s"])
    cm.table(["Log", "Students", "Requests", "Time without any request", "Share of full speed in use", "99% of first tokens within"], rows)


# Universities that share one server from different time zones (hours ahead of the first one), in equal shares.
ZONES = {
    "One university": (0,),
    "European Union, up to two hours apart": (0, 1, 2),
    "Two universities, 12 hours apart": (0, 12),
    "Three universities, 8 hours apart": (0, 8, 16),
}


def run_zones(zones):
    return most_students(cm.central(cm.load_inputs()), zones=zones)


def time_zones():
    """Course assistant, medium model on 2 H100, log without growth: peak factor when universities in other time zones
    share the server, and what it changes in the cost model."""
    inputs = cm.load_inputs()
    v = cm.central(inputs)
    with Pool() as pool:
        results = pool.map(run_zones, list(ZONES.values()), chunksize=1)
    uses = [u for u in cm.USES if u != "light"]
    print("## Universities in other time zones share the server\n")
    rows = []
    for (name, _), (students, factor) in zip(ZONES.items(), results):
        for months in (v["active_months"], 12):
            x = {**v, "peak_factor": factor, "active_months": months}
            rows.append([name, f"{months:g}", f"{students:,.0f}", f"{factor:.1f}",
                         f"{100 * cm.most_used(x, cm.SETUPS['medium-h100'], 4):.1f}%",
                         f"{100 * cm.most_used(x, cm.SETUPS['medium'], 8):.1f}%",
                         *(f"{b / 1000:,.0f}" if (b := cm.break_even(own, cm.SAME_MODEL_AS_A_SERVICE[own], x, u)) else "-"
                           for own in ("own-medium", "own-large") for u in uses)])
    cm.table(["Scenario", "Months of use", "Students per copy", "Peak factor", "Most used, 4 H100", "Most used, 8 B200",
              *(f"{m}, {cm.USES[u].lower()}" for m in ("Medium", "Large") for u in uses)], rows)
    print("Students per copy: course assistant, medium model on 2 H100, served on time in the busiest week.\n"
          "Last eight columns: thousands of students from which own hardware is cheaper than the same model from a provider.\n")


if __name__ == "__main__":
    time_zones() if sys.argv[1:] == ["zones"] else main()
