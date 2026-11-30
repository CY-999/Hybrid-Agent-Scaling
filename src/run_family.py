"""Optional independent rerun in a fresh, user-supplied AppWorld root; offline by default."""

import argparse
import hashlib
import random
from agent import batch, rollout, choose
from extension import grade
from billing import CAP, setup
from settings import ROOT, OUT, PACKAGE, read, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--families", type=int, choices=range(1, 57), default=1, metavar="1..56"
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="send paid requests with an explicitly configured cap",
    )
    args = parser.parse_args()
    if not args.execute:
        print("Offline. See scripts/verify.py to reproduce published estimates.")
        return
    if CAP <= 0:
        parser.error("Set a positive HYBRID_CAP_CNY before opting into paid sampling.")
    manifest = ROOT / "data/datasets/test_normal.txt"
    config = read(PACKAGE / "config/protocol.json")
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == config["dataset_sha256"]
    ids = manifest.read_text().split()
    groups = sorted({t.split("_")[0] for t in ids})
    random.Random(config["seed"]).shuffle(groups)
    tasks = [
        t
        for group in groups[: args.families]
        for t in sorted(ids)
        if t.startswith(group + "_")
    ]
    setup()
    design = OUT / "design.json"
    if design.exists():
        assert read(design)["tasks"] == tasks
    else:
        save(design, {"tasks": tasks})
    phase = "test9b"
    batch([(t, a, phase) for t in tasks for a in "BCRDE"], rollout)
    batch([(t, k, phase) for t in tasks for k in ("BC", "BR", "BCDE")], choose)
    batch([(t, phase) for t in tasks], grade)


if __name__ == "__main__":
    main()
