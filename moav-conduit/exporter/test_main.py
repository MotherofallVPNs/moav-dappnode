"""Run: python3 -I exporter/test_main.py  (stdlib only)"""
import copy
import importlib.util
import pathlib
import unittest

spec = importlib.util.spec_from_file_location("main", pathlib.Path(__file__).with_name("main.py"))
main = importlib.util.module_from_spec(spec)
spec.loader.exec_module(main)


def fresh():
    return copy.deepcopy(main.state)


def scrape(down, up, uptime, clients=0):
    return {
        "conduit_bytes_downloaded": down,
        "conduit_bytes_uploaded": up,
        "conduit_uptime_seconds": uptime,
        "conduit_connected_clients": clients,
    }


class AccumulateTest(unittest.TestCase):
    def test_counts_deltas_and_never_goes_down_across_a_restart(self):
        st = fresh()
        main.accumulate(st, scrape(100, 10, 30), 1000)
        main.accumulate(st, scrape(250, 40, 45), 1015)
        self.assertEqual(st["bytes"], {"downloaded": 250, "uploaded": 40})
        # Relay restarts: counters back near zero, uptime back to a few seconds.
        main.accumulate(st, scrape(30, 5, 15), 1030)
        self.assertEqual(st["bytes"], {"downloaded": 280, "uploaded": 45})
        self.assertEqual(st["restarts"], 1)
        main.accumulate(st, scrape(80, 9, 30), 1045)
        self.assertEqual(st["bytes"], {"downloaded": 330, "uploaded": 49})

    def test_a_restart_that_outgrows_the_old_counter_is_caught_by_uptime(self):
        st = fresh()
        main.accumulate(st, scrape(100, 10, 300), 1000)
        main.accumulate(st, scrape(500, 50, 20), 1015)  # bigger than before, but uptime dropped
        self.assertEqual(st["bytes"], {"downloaded": 600, "uploaded": 60})

    def test_partial_scrape_changes_nothing(self):
        st = fresh()
        main.accumulate(st, scrape(100, 10, 30), 1000)
        before = copy.deepcopy(st)
        self.assertFalse(main.accumulate(st, {"conduit_uptime_seconds": 5.0}, 1015))
        self.assertEqual(st, before)

    def test_last_client_is_recorded_only_with_a_client(self):
        st = fresh()
        main.accumulate(st, scrape(0, 0, 10, clients=0), 1000)
        self.assertEqual(st["last_client"], 0)
        main.accumulate(st, scrape(5, 5, 25, clients=2), 1015)
        self.assertEqual(st["last_client"], 1015)

    def test_parse_samples_skips_labelled_series_and_comments(self):
        text = '# HELP a b\nconduit_idle_seconds 4.5e+01\nconduit_build_info{x="y"} 1\nconduit_is_live 1\n'
        self.assertEqual(main.parse_samples(text), {"conduit_idle_seconds": 45.0, "conduit_is_live": 1.0})


if __name__ == "__main__":
    unittest.main()
