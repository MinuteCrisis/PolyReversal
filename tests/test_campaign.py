import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from polyreversal.campaign import paper_worker
from polyreversal.store import Store


class CampaignTests(unittest.TestCase):
    def test_paper_portfolios_checkpoint_and_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory)/"campaign.sqlite")
            start = time.time()-100
            def row(ts, up, down):
                def book(p):
                    return {"asks":[{"price":p,"size":100}], "bids":[{"price":p-.01,"size":100}]}
                return dict(market="m", coin="BTC", start=start, end=start+900, ts=ts,
                            fee_rate=.01, up=book(up), down=book(down))
            store.market({"market":"m","slug":"m","end":start+900})
            for ts, up, down in ((start+10,.2,.81),(start+12,.2,.81),
                                 (start+20,.8,.2),(start+22,.8,.2)):
                store.snapshot(row(ts, up, down))
            asyncio.run(paper_worker(store, start, once=True))
            first = store.setting("campaign_paper_comparison")
            self.assertEqual(first["baseline"]["trades"], 1)
            self.assertEqual(len(first), 4)
            asyncio.run(paper_worker(store, start, once=True))
            second = store.setting("campaign_paper_comparison")
            self.assertEqual(first["baseline"]["ending"], second["baseline"]["ending"])
            self.assertEqual(second["baseline"]["trades"], 1)
            store.close()
