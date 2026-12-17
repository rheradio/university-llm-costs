"""Checks of the simulation against measurements that it does not use, theory and hand calculations.

    python3 model/test_simulate_load.py
"""
import csv
import random
import unittest

import cost_model as cm
import simulate_load as sl


def curves(setup, tokens_in, tokens_out):
    with open(cm.DATA / "speed_curves.csv", encoding="utf-8") as f:
        return [r for r in csv.DictReader(f)
                if (r["setup"], r["input_tokens"], r["output_tokens"]) == (setup, str(tokens_in), str(tokens_out))]


def random_arrivals(rate, count, read, write, seed=3):
    """Requests at a constant mean rate, with lengths of answer that also vary at random."""
    rng, now, requests = random.Random(seed), 0.0, []
    for _ in range(count):
        now += rng.expovariate(rate)
        requests.append((now, read, write(rng)))
    return requests


class Measurements(unittest.TestCase):
    def test_speed_with_answers_of_8192_tokens(self):
        # This third shape of the benchmark is not used in the fit.
        for setup, points in (("medium-h100", 5), ("medium", 6)):
            server, rows = sl.load_server(setup), curves(setup, 1024, 8192)
            self.assertEqual(len(rows), points)
            for r in rows:
                n = int(r["simultaneous_requests"])
                model = 9216 / (server.read * 1024 + server.step[n] / n * 8192)
                self.assertAlmostEqual(model / float(r["tokens_per_second"]), 1, delta=0.11)

    def test_first_token(self):
        # Reading 8,192 tokens takes the measured time to the first token, with little traffic. Not used in the fit.
        for setup in ("medium-h100", "medium"):
            measured = float(curves(setup, 8192, 1024)[0]["first_token_median_s"])
            self.assertAlmostEqual(sl.load_server(setup).read * 8192 / measured, 1, delta=0.1)

    def test_random_arrivals_as_in_mlperf(self):
        # NVIDIA and AMD systems keep 77-105% of their top speed when requests arrive at random. Derived from official
        # results; not verified by MLCommons Association.
        with open(cm.DATA / "mlperf.csv", encoding="utf-8") as f:
            kept = [float(r["server_tokens_s"]) / float(r["offline_tokens_s"]) for r in csv.DictReader(f) if "Intel" not in r["gpu"]]
        self.assertEqual((round(min(kept), 2), round(max(kept), 2)), (0.77, 1.05))
        for setup in sl.COPIES:
            server = sl.load_server(setup)
            full = sl.full_speed(server, 1024, 1024)
            for share, expected in ((0.77, True), (1.05, False)):
                requests = random_arrivals(share * full, 20000, 1024, lambda rng: max(1, round(rng.expovariate(1 / 1024))))
                self.assertIs(sl.on_time(server, requests), expected, (setup, share))


class Theory(unittest.TestCase):
    def test_mean_wait_of_a_queue(self):
        # One place, fixed service of 1 s and 60% of use: the mean wait is 0.6 / (2 x 0.4) s and the server rests 40% of the time.
        requests = random_arrivals(0.6, 200000, 0, lambda rng: 1)
        first, _, idle = sl.serve(sl.Server(0.0, [1.0, 1.0], 1), requests)
        self.assertAlmostEqual(sum(first) / len(first), 0.75, delta=0.02)
        self.assertAlmostEqual(idle / requests[-1][0], 0.4, delta=0.01)


class HandCalculations(unittest.TestCase):
    def test_two_requests(self):
        # A reads from 0 to 1 s and writes one token by 2 s. B arrives and reads until 3 s while A stops.
        # Both write one token by 4.5 s, so B ends. A writes its third token by 5.5 s.
        server = sl.Server(0.001, [1.0, 1.0, 1.5], 2)
        first, later, idle = sl.serve(server, [(0, 1000, 3), (2, 1000, 1)])
        self.assertEqual((first, later, idle), ([1.0, 1.0], [1.5, 1.5], 0.0))

    def test_wait_for_a_place(self):
        # With one place, B waits until A ends at 3 s.
        first, _, _ = sl.serve(sl.Server(0.0, [1.0, 1.0], 1), [(0, 10, 3), (1, 10, 1)])
        self.assertEqual(first, [0.0, 2.0])

    def test_simulated_week(self):
        log = sl.load_log(1)
        week = sl.busy_week(log, 100000, 4500, 264)
        self.assertEqual(len(week), 100000)
        self.assertAlmostEqual(sum(r[2] for r in week) / 100000 / 264, 1, delta=0.02)
        self.assertAlmostEqual(sum(r[1] for r in sl.busy_week(log, 100000, 4500, 264, vary_input=True)) / 100000 / 4500, 1, delta=0.02)
        for day in range(7):  # same share of requests each day as in the log
            share = [sum(r[0] // 86400 == day for r in x) / len(x) for x in (log, week)]
            self.assertAlmostEqual(share[0], share[1], delta=0.01)


class TimeZones(unittest.TestCase):
    def test_one_zone_changes_nothing(self):
        log = sl.load_log(1)
        self.assertEqual(sl.busy_week(log, 5000, 100, 100), sl.busy_week(log, 5000, 100, 100, zones=(0,)))

    def test_three_zones_flatten_the_hours(self):
        def peak(week):
            hours = [0] * 168
            for second, _, _ in week:
                hours[int(second // 3600) % 168] += 1
            return max(hours) * 168 / len(week)
        log = sl.load_log(1)
        one, three = (peak(sl.busy_week(log, 50000, 100, 100, zones=z)) for z in ((0,), (0, 8, 16)))
        self.assertLess(three, 0.8 * one)


class Calculator(unittest.TestCase):
    def test_peak_factor_comes_from_the_simulation(self):
        low, central, high = cm.load_inputs()["peak_factor"]
        v = cm.central(cm.load_inputs())
        for value, case in ((central, {}), (high, dict(number=3)), (low, dict(efficiency=1.0))):
            self.assertAlmostEqual(sl.most_students(v, **case)[1] / value, 1, delta=0.05)


if __name__ == "__main__":
    unittest.main()
