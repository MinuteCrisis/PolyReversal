import sqlite3
import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from polyreversal import prearmed_forward
from polyreversal.daily_budget_shadow import update
from polyreversal.models import Snapshot
from polyreversal.shadow_forward import replay, CANDIDATES
from polyreversal.simulator import Config, Simulator
from test_daily_budget_shadow import make_source


class ForwardReplayParityTests(unittest.TestCase):
    def test_delayed_settlement_and_chunked_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/"source.sqlite"
            make_source(path)
            with closing(sqlite3.connect(path)) as db:
                with db:
                    db.execute("DELETE FROM snapshots WHERE ts>=20")
                rows = [Snapshot.parse(json.loads(p)) for (p,) in
                        db.execute("SELECT payload FROM snapshots ORDER BY ts,market")]
                outcomes = dict(db.execute("SELECT id,outcome FROM markets"))
                times = dict(db.execute("SELECT id,resolved_at FROM markets"))
                cfg = Config(controller="drawdown")
                result = replay(db, cfg, "prearmed", 0, 900, 1000)
                for name, factory in (("control", Simulator), ("candidate", CANDIDATES["prearmed"][0])):
                    direct = factory(cfg).run(rows, outcomes, as_of=1000, resolution_times=times)
                    self.assertEqual(result["models"][name]["trade_details"], direct["trade_details"])
                    self.assertAlmostEqual(result["models"][name]["ending"], direct["ending"])
                    before = factory(cfg).run(rows, outcomes, as_of=950, resolution_times=times)
                    self.assertEqual(len(before["open_positions"]), 1)
                    self.assertEqual(before["trades"], 0)
            state = Path(directory)/"shadow.sqlite"
            options = dict(candidate_factory=CANDIDATES["prearmed"][0],
                           candidate_file="prearmed_hedge_simulator.py", candidate_name="prearmed")
            update(path, state, now=10, **options)
            pending = update(path, state, now=960, **options)
            self.assertEqual(pending["models"]["prearmed"]["open_positions"], 1)
            saved = update(path, state, now=1010, **options)
            for shadow_name, gate_name in (("control", "control"), ("prearmed", "candidate")):
                self.assertAlmostEqual(saved["models"][shadow_name]["net_profit"],
                                       result["models"][gate_name]["net_profit"])
