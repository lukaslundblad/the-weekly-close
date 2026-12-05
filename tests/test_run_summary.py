import unittest

from weekly_close import run_summary


class TestRunSummary(unittest.TestCase):
    def test_summary_lists_failures_and_outlook_sources(self):
        with self.assertLogs("weekly_close.run_summary", level="INFO") as logs:
            with run_summary.tracking():
                run_summary.stock_done("A.ST", ok=True)
                run_summary.stock_done("B.ST", ok=False)
                run_summary.no_prices("C.ST")
                run_summary.section_failed("world markets")
                run_summary.outlook("model")
                run_summary.outlook("model")
                run_summary.outlook("cached")
        line = logs.output[-1]
        self.assertIn("2 stocks in", line)
        self.assertIn("1 built, 1 failed (B.ST)", line)
        self.assertIn("no price data: C.ST", line)
        self.assertIn("overview sections failed: world markets", line)
        self.assertIn("AI outlook: 1 cached, 2 model", line)

    def test_recording_outside_a_run_does_nothing(self):
        run_summary.stock_done("A.ST", ok=True)  # must not raise

    def test_text_with_nothing_recorded(self):
        summary = run_summary.RunSummary(started=0.0)
        self.assertEqual(
            summary.text(now=1.5),
            "Run summary: 0 stocks in 1.5 s; 0 built, 0 failed; no price data: none; overview sections failed: none",
        )


if __name__ == "__main__":
    unittest.main()
