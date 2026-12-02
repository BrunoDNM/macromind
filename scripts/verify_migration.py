"""Verify original application sources, datasets and historical artifacts unchanged."""
from pathlib import Path
import hashlib
import json

root = Path(__file__).resolve().parents[1]
expected = json.loads((root / "reports/migration/original-sha256.json").read_text())
changed = [name for name, digest in expected.items()
           if not (root / name).is_file()
           or hashlib.sha256((root / name).read_bytes()).hexdigest() != digest]
if changed:
    raise SystemExit("Original files changed: " + ", ".join(changed))
print(json.dumps({"original_files_verified": len(expected), "changes": changed}))
