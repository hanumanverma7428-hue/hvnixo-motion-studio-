import json
from pathlib import Path
PRESET_DIR = Path(__file__).resolve().parents[2] / "presets"
def list_presets():
    out = []
    for p in sorted(PRESET_DIR.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out.append({"id": d["id"], "description": d.get("description", "")})
    return out
def load_preset(name):
    p = PRESET_DIR / (name if name.endswith(".json") else f"{name}.json")
    if not p.exists(): raise FileNotFoundError(f"Preset not found: {name}")
    return json.loads(p.read_text(encoding="utf-8"))
