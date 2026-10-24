import urllib.request
import json

url = "http://localhost:8000/openapi.json"
req = urllib.request.urlopen(url)
schema = json.loads(req.read().decode())

paths = schema.get("paths", {})
print(f"Total OpenAPI Paths: {len(paths)}\n")

inventory = []

for path, path_item in paths.items():
    for method, op in path_item.items():
        if method.lower() not in ("get", "post", "put", "delete", "patch"):
            continue
        summary = op.get("summary", "")
        description = (op.get("description") or "").strip().split("\n")[0]
        security = op.get("security", [])
        auth_required = "Yes" if security else "No"
        tags = ", ".join(op.get("tags", []))
        
        # Check description or responses for privilege info
        privilege = "-"
        if "privilege" in description.lower():
            privilege = description
        
        inventory.append({
            "method": method.upper(),
            "path": path,
            "auth": auth_required,
            "tags": tags,
            "summary": summary or description,
        })

# Also WebSocket route is not in openapi.json, so add /ws/session/{session_id}
inventory.append({
    "method": "WS",
    "path": "/ws/session/{session_id}",
    "auth": "Yes",
    "tags": "WebSocket",
    "summary": "WebSocket real-time learning session stream"
})

print(f"{'METHOD':<7} | {'PATH':<55} | {'AUTH':<6} | {'TAGS':<15} | {'SUMMARY'}")
print("-" * 120)
for item in sorted(inventory, key=lambda x: (x['path'], x['method'])):
    print(f"{item['method']:<7} | {item['path']:<55} | {item['auth']:<6} | {item['tags']:<15} | {item['summary']}")
