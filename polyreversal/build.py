"""Fingerprint the paper decision and execution implementation."""
import hashlib
from pathlib import Path

FILES = ("build.py", "bot.py", "simulator.py", "models.py", "liquidity.py", "features.py",
         "sizing.py", "controller.py", "allocation.py", "ev_gate.py", "predictor.py",
         "sequential_research.py", "reversal_labels.py")


def fingerprint():
    root = Path(__file__).parent
    digest = hashlib.sha256()
    for name in FILES:
        digest.update(name.encode()+b"\0"+(root/name).read_bytes()+b"\0")
    return digest.hexdigest()
