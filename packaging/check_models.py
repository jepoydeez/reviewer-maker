"""Asks Ollama whether every model on the list still exists, and shows its sizes. Run when the list is changed."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from rm import updates
cat = json.loads((Path(updates.__file__).parent / "models.json").read_text(encoding="utf-8"))
assert updates.good_list(cat), "the list has a wrong field"
bad = 0
for m in cat["models"] + cat["others"]:
    p = updates.published(m["tag"])
    print(m["tag"], p and p[1:], "listed:", m.get("size_gb"), m.get("text_gb"))
    bad += not p or "size_gb" in m and abs(p[1] - m["size_gb"]) > 0.35
sys.exit(bool(bad))
