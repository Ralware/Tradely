"""Export the backend indicator field contract used by SuperView's offline editor."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.chart_indicators import GROUPS, RESEARCH_SCHEMA_VERSION  # noqa: E402

if __name__ == "__main__":
    output = ROOT / "frontend/src/indicators/indicatorSchema.generated.json"
    packages = ("smc", "superview_smc_v1", "superview_squeeze_v1")
    contract = {"version": RESEARCH_SCHEMA_VERSION, "fields": {key: GROUPS[key] for key in packages}}
    output.write_text(json.dumps(contract, indent=2) + "\n", encoding="utf-8")
