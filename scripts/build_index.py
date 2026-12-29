import json, pathlib

entries = []
for path in sorted(pathlib.Path("extensions").glob("*.json")):
    data = json.loads(path.read_text())
    entries.append({
        "name": path.stem,
        "author": data["repo"].split("/")[3],
        "repo": data["repo"],
        "path": data.get("path", ""),
        "commit": data["commit"],
    })

pathlib.Path("extensions.json").write_text(
    json.dumps({"extensions": entries, "count": len(entries)}, indent=2) + "\n"
)