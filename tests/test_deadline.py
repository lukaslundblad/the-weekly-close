import threading
import time
import unittest

from weekly_close.deadline import call_with_deadline, map_with_deadline


class MapWithDeadlineTests(unittest.TestCase):
    def test_results_keep_the_input_order(self):
        def slow_first(n):
            time.sleep(0.05 if n == 1 else 0)
            return n * 10

        self.assertEqual(
            map_with_deadline(slow_first, [1, 2, 3], workers=3, timeout=5, on_timeout=lambda n: None), [10, 20, 30]
        )

    def test_a_stuck_item_gets_the_fallback_and_the_rest_still_run(self):
        release = threading.Event()

        def work(n):
            if n == "stuck":
                release.wait(10)
            return n.upper()

        started = time.monotonic()
        with self.assertLogs("weekly_close.deadline", level="WARNING") as logs:
            out = map_with_deadline(
                work, ["a", "stuck", "b", "c"], workers=1, timeout=0.2, on_timeout=lambda n: f"timeout:{n}"
            )
        release.set()
        self.assertEqual(out, ["A", "timeout:stuck", "B", "C"])
        self.assertLess(time.monotonic() - started, 3)  # one worker, yet the stuck item freed its slot
        self.assertIn("stuck", logs.output[0])

    def test_never_more_than_workers_at_once(self):
        running = 0
        peak = 0
        lock = threading.Lock()

        def work(n):
            nonlocal running, peak
            with lock:
                running += 1
                peak = max(peak, running)
            time.sleep(0.02)
            with lock:
                running -= 1
            return n

        map_with_deadline(work, range(10), workers=3, timeout=5, on_timeout=lambda n: None)
        self.assertLessEqual(peak, 3)

    def test_an_error_is_raised_to_the_caller(self):
        def work(n):
            raise ValueError("bad")

        with self.assertRaises(ValueError):
            map_with_deadline(work, [1], workers=1, timeout=5, on_timeout=lambda n: None)

    def test_no_items(self):
        self.assertEqual(map_with_deadline(str, [], workers=2, timeout=1, on_timeout=str), [])


class CallWithDeadlineTests(unittest.TestCase):
    def test_returns_the_value(self):
        self.assertEqual(call_with_deadline(lambda: 7, timeout=5, on_timeout=lambda: 0, name="x"), 7)

    def test_gives_the_fallback_after_the_limit(self):
        stop = threading.Event()
        with self.assertLogs("weekly_close.deadline", level="WARNING"):
            value = call_with_deadline(lambda: stop.wait(10), timeout=0.1, on_timeout=lambda: "late", name="stage")
        stop.set()
        self.assertEqual(value, "late")


if __name__ == "__main__":
    unittest.main()
