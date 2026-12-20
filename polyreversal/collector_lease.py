"""Prevent two collectors from writing to the same paper database."""
import json


def acquire(store, now, max_age=90):
    if max_age <= 0:
        raise ValueError("Lease age must be positive")
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
        status = store.setting("predictor_status")
        heartbeat = store.setting("predictor_heartbeat", 0)
        if status == "running" and (not isinstance(heartbeat, (int, float))
                                    or now-heartbeat < max_age):
            raise RuntimeError("A collector is already running against this database")
        for key, value in (("predictor_status", "running"), ("predictor_stop", False),
                           ("predictor_heartbeat", now)):
            store.db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))
