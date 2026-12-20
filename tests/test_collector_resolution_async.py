import asyncio
import unittest
from unittest.mock import patch

from polyreversal import predictor_data


class StoreStub:
    def __init__(self):
        self.values = {}

    def setting(self, key, default=None):
        return self.values.get(key, default)

    def set_setting(self, key, value):
        self.values[key] = value


class ResolutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_cancels_one_nonoverlapping_resolution(self):
        store = StoreStub()
        calls = []
        cancelled = asyncio.Event()
        async def stream(*args, **kwargs):
            await asyncio.Event().wait()
        async def resolve(*args):
            calls.append(1)
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        sleep = asyncio.sleep
        ticks = []
        async def tick(_):
            await sleep(0)
            ticks.append(1)
            if len(ticks) == 3:
                store.set_setting("predictor_stop", True)
        with patch.object(predictor_data, "stream", stream), \
             patch.object(predictor_data, "resolve_pending", resolve), \
             patch.object(predictor_data.asyncio, "sleep", tick):
            await predictor_data.collect(store, 1, continuous=True, reference="none")
        self.assertEqual(len(calls), 1)
        self.assertTrue(cancelled.is_set())
        self.assertEqual(store.setting("predictor_status"), "stopped")
