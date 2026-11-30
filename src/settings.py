from pathlib import Path
import os, json

PACKAGE = Path(__file__).resolve().parents[1]
ROOT = Path(os.getenv("APPWORLD_ROOT", ".")).resolve()
OUT = ROOT / "runs" / "hybrid_public"


def read(p):
    return json.loads(p.read_text())


def save(p, x):
    p.write_text(json.dumps(x, indent=2, ensure_ascii=False) + "\n")
