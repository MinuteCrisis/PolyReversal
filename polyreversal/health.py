"""Read-only live SQLite health probe for the Windows health command."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', default='data/predictor-live.sqlite')
    args = parser.parse_args()
    uri = Path(args.db).resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
        latest = db.execute('SELECT max(ts) FROM snapshots').fetchone()[0]
        settings = {key: json.loads(value) for key, value in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('predictor_heartbeat','predictor_status','bot_heartbeat')")}
    now = time.time()
    age = lambda stamp: None if stamp is None else now - stamp
    print(json.dumps({'market_age': age(latest), 'collector_age': age(settings.get('predictor_heartbeat')),
                      'collector_status': settings.get('predictor_status'), 'bot_age': age(settings.get('bot_heartbeat'))}))


if __name__ == '__main__':
    main()
