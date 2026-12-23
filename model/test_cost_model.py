"""Checks of the calculator against published figures and hand calculations.

    python3 model/test_cost_model.py
"""
import csv
import statistics
import unittest

import cost_model as cm

INPUTS = cm.load_inputs()
V = cm.central(INPUTS)
HOUR, YEAR = 3600, cm.HOURS_PER_YEAR * 3600


class PublishedFigures(unittest.TestCase):
    def test_bwgpt_bill_of_february_2025(self):
        # Millions of tokens. First route: 144 new, 290 cached, 11 output, in USD at 0.92 EUR. Second: 151 new, 8 output, in EUR.
        first = cm.token_bill(144e6, 290e6, 11e6, (2.5, 1.25, 10)) * 0.92
        second = cm.token_bill(151e6, 0, 8e6, (2.88, 0, 11.52))
        self.assertAlmostEqual(first + second, 1292.94, places=2)

    def test_gwdg_price_per_token(self):
        # GWDG prints 0.11 and 1.11 EUR per million tokens, about 10% below its own formula.
        rate = cm.GWDG_RATES["h100"]
        self.assertAlmostEqual(V["qwen3.6-35b.h100.input_s"] * rate * 1e6 / V["gwdg.input"], 1, delta=0.101)
        self.assertAlmostEqual(V["qwen3.6-35b.h100.output_s"] * rate * 1e6 / V["gwdg.output"], 1, delta=0.101)

    def test_gwdg_price_per_hour(self):
        for gpu, hour in (("h100", 2.67), ("h200", 3.18), ("b200", 5.00)):
            self.assertAlmostEqual(cm.GWDG_RATES[gpu] * HOUR, hour, delta=0.01)

    def test_pan_et_al_break_even(self):
        # Qwen3-30B on a 2,000 USD card against GPT-5: 114.0 million tokens per month, one third of them input.
        api = cm.token_bill(114.0e6 / 3, 0, 114.0e6 * 2 / 3, (1.25, 0, 10))
        electricity = 0.575 * 160 * 0.15
        self.assertAlmostEqual(2000 / (api - electricity), 2.5, delta=0.05)

    def test_gwdg_plan_for_all_german_universities(self):
        # The plan does not say which use its 1,440 GPUs would serve: today's (1 request per user and day)
        # or the one it expects (10). They should at least lie between the two, with a tolerance of 10%.
        now, expected = (cm.national_plan_gpus(V, cm.SETUPS["medium-h100"], n) for n in (1, 10))
        self.assertEqual(cm.NATIONAL_PLAN["gpus"], 1440)
        self.assertTrue(now <= 1440 <= 1.1 * expected, (now, expected))

    def test_cost_per_gpu_is_below_gwdg_but_not_far(self):
        # The plan asked for a factor of two. H100 and H200 meet it; B200 does not (0.47).
        # GWDG adds a downtime factor that it does not publish, so our figure should be the lower one.
        for gpu, rate in cm.GWDG_RATES.items():
            ratio = sum(cm.hardware_cost(V, gpu, 300).values()) / 300 / (rate * YEAR)
            self.assertTrue(0.45 < ratio < 1, (gpu, ratio))


class Speed(unittest.TestCase):
    def test_fit_returns_the_two_measurements(self):
        a, b = cm.fit_speed(4160, 10284)
        self.assertAlmostEqual(2048 / (1024 * a + 1024 * b), 4160)
        self.assertAlmostEqual(9216 / (8192 * a + 1024 * b), 10284)

    def test_fit_predicts_a_third_measurement(self):
        for gpu in ("h100", "b200"):
            key = f"gpt-oss-120b.{gpu}."
            a, b = cm.fit_speed(V[key + "1k1k"], V[key + "8k1k"])
            self.assertAlmostEqual(9216 / (1024 * a + 8192 * b) / V[key + "1k8k"], 1, delta=0.25)

    def test_long_sessions_match_the_coding_benchmark(self):
        # InferenceX run 41003299710: each B200 reads 19,335 tokens (97.6% reused) and writes 124 per second.
        a, b = cm.fit_speed(V["glm-5.1.b200.1k1k"], V["glm-5.1.b200.8k1k"])
        extrapolated = a * 19335 * (0.024 + V["cached_cost"] * 0.976) + b * 124
        self.assertAlmostEqual(extrapolated / V["long_context"], 1, delta=0.05)


class Data(unittest.TestCase):
    def test_server_prices_match_the_contracts(self):
        with open(cm.DATA / "server_contracts.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        used = [float(r["price_eur"]) / int(r["gpus"]) for r in rows if r["used_for"] == "b200 median"]
        self.assertEqual(len(used), 7)
        self.assertAlmostEqual(V["b200.price"], statistics.median(used), delta=1)
        self.assertAlmostEqual(INPUTS["b200.price"][0], min(used), delta=1)

    def test_ranges_are_ordered_and_sourced(self):
        for key, (low, mid, high) in INPUTS.items():
            self.assertTrue(low <= mid <= high, key)
        with open(cm.DATA / "cost_inputs.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                self.assertTrue(r["url"] or r["grade"] == "assumption", r["key"])


class Model(unittest.TestCase):
    def test_gpu_time_by_hand(self):
        # 2,048 tokens, half of them output, at 4,160 tokens per second and half of the benchmark speed.
        self.assertAlmostEqual(cm.gpu_time({**V, "efficiency": 0.5}, cm.SETUPS["medium-h100"], 1024, 0, 1024), 2 * 2048 / 4160)

    def test_one_server_by_hand(self):
        parts = cm.hardware_cost(V, "b200", 8)
        self.assertAlmostEqual(parts["hardware"], 8 * 45358 / 4)
        self.assertAlmostEqual(parts["maintenance"], 0.12 * 90716)
        self.assertAlmostEqual(parts["energy"], 14.3 * 0.43 * 1.52 * 8760 * 0.18, places=2)
        self.assertEqual(parts["staff"], 88200)
        self.assertAlmostEqual(parts["overhead"] / sum(parts.values()), 0.09)

    def test_gpus_by_hand(self):
        v = {"efficiency": 0.5, "cached_cost": 0.1, "active_share": 0.5, "peak_factor": 4, "spare_copies": 1,
             "m.g.1k1k": 2048 / (1024 * 3e-4), "m.g.8k1k": 9216 / (8192 * 1e-4 + 1024 * 2e-4),
             "u.fresh": 900_000, "u.cached": 1_000_000, "u.output": 50_000}
        setup = cm.Setup("", "m", "g", 1, 8)
        # 1e-4 s per input token and 2e-4 s per output token: (100 + 10) / 0.5 = 220 s per active student.
        self.assertAlmostEqual(cm.gpu_seconds(v, setup, "u"), 220)
        # 500,000 active students keep 41.9 GPUs busy; four times that at the peak is 168 copies, plus one spare.
        self.assertEqual(cm.gpus_needed(v, setup, "u", 1_000_000), 176)

    def test_shared_service(self):
        self.assertEqual([cm.plan_price(n) for n in (30, 31, 60_000, 120_000)], [1000, 2000, 100_000, 200_000])

    def test_cost_per_student_falls_with_size(self):
        for option in (*cm.SETUPS, *cm.CHEAPEST, *cm.APIS, "shared", "licence"):
            for use in cm.USES:
                costs = [cm.yearly_cost(option, V, use, n) / n for n in (5000, 30_000, 200_000)]
                self.assertEqual(costs, sorted(costs, reverse=True), (option, use))

    def test_break_even_is_where_the_order_changes(self):
        n = cm.break_even("own-medium", "api-sol", V, "tutor")
        cheaper = [cm.yearly_cost("own-medium", V, "tutor", k) <= cm.yearly_cost("api-sol", V, "tutor", k)
                   for k in (n - 1000, n)]
        self.assertEqual(cheaper, [False, True])

    def test_use_that_matches_an_api_by_hand(self):
        # Eight B200 all year, at 100 GPU-seconds per active student and month, against EUR 1 for the same tokens.
        v = {**V, "efficiency": 1, "usd_per_eur": 1, "gpt-oss-120b.b200.1k1k": 2048 / (1024 * 3e-4),
             "gpt-oss-120b.b200.8k1k": 9216 / (8192 * 1e-4 + 1024 * 2e-4), "course.fresh": 800_000, "course.cached": 0,
             "course.output": 100_000, "gpt-oss-120b.input": 1, "gpt-oss-120b.output": 2}
        at_full_speed = 8 * YEAR / 100 / 0.91
        share = (sum(cm.hardware_cost(V, "b200", 8).values()) - 44100 / 0.91) / at_full_speed
        self.assertAlmostEqual(cm.break_even_use(v, cm.SETUPS["medium"], "api-medium", "course", 8), share)

    def test_tokens_that_match_an_api_by_hand(self):
        # What one server costs above the gateway, divided by the provider's price of the tokens of a course assistant.
        read, write = V["course.fresh"] + V["course.cached"], V["course.output"]
        price = (read * 0.09 + write * 0.47) / (read + write) / 1.0733 / 0.91  # EUR per million tokens, with overhead
        extra = sum(cm.hardware_cost(V, "h100", 4).values()) - 44100 / 0.91
        tokens = cm.tokens_to_match(V, cm.SETUPS["medium-h100"], "api-medium", "course", 4)
        self.assertAlmostEqual(tokens / (extra / price * 1e6 / 365), 1, places=6)

    def test_bill_of_the_french_federation(self):
        # 107 million input and 6.5 million output tokens per day, at USD 0.09 and 0.47 per million.
        self.assertAlmostEqual(cm.bill_per_year(V, "gpt-oss-120b", 107e6, 6.5e6), (9.63 + 3.055) * 365 / 1.0733, places=4)

    def test_students_never_use_more_than_the_peaks_allow(self):
        for s in cm.SETUPS.values():
            for use in cm.USES:
                for n in (5000, 30_000, 200_000):
                    self.assertLessEqual(cm.share_used(V, s, use, n), cm.most_used(V, s, cm.gpus_needed(V, s, use, n)))

    def test_course_assistants_are_cheaper_at_the_provider_in_every_scenario(self):
        for name, v in cm.scenarios(INPUTS).items():
            self.assertIsNone(cm.break_even("own-medium", "api-medium", v, "course"), name)

    def test_share_cheaper(self):
        self.assertEqual(cm.share_cheaper("licence", "licence", INPUTS, "course", 30_000), 1)
        # A service with no model costs less than any that needs the same staff and also pays for tokens.
        free = {**INPUTS, **{f"gpt-6-luna.{k}": (0, 0, 0) for k in ("input", "cached", "output")}}
        self.assertEqual(cm.share_cheaper("api-sol", "api-luna", free, "course", 30_000), 0)


class Estimate(unittest.TestCase):
    def test_estimate_for_one_university(self):
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cm.estimate(30000, "course")
        text = out.getvalue()
        self.assertIn("30,000 enrolled students", text)
        own = cm.yearly_cost("medium-h100", V, "course", 30000)
        self.assertIn(cm.euros(own), text)          # the same cost as Table 10 of the article
        self.assertIn("at no size up to 500,000 students", text)

    def test_estimate_with_own_inputs(self):
        import contextlib, io, tempfile, pathlib
        rows = (cm.DATA / "cost_inputs.csv").read_text(encoding="utf-8").splitlines()
        rows = [r.replace("people,fte_cost,EUR per person per year,60000,88200,", "people,fte_cost,EUR per person per year,60000,44100,") for r in rows]
        with tempfile.TemporaryDirectory() as d:
            mine = pathlib.Path(d) / "my_inputs.csv"
            mine.write_text("\n".join(rows) + "\n", encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                cm.estimate(30000, "course", mine)
        cheaper = cm.yearly_cost("medium-h100", {**V, "fte_cost": 44100}, "course", 30000)
        self.assertIn(cm.euros(cheaper), out.getvalue())   # half the cost of a person lowers the yearly cost


if __name__ == "__main__":
    unittest.main()
