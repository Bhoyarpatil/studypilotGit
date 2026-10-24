import sys
import os

server_dir = r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\devzees-edutechai-server"
sys.path.insert(0, server_dir)
os.chdir(server_dir)

from app.routers import auth, learning, quiz, roles, subscriptions, users, websocket, exports, admin

routers = [
    ("Auth", "/api/v1", auth.router),
    ("Users", "/api/v1", users.router),
    ("Roles", "/api/v1", roles.router),
    ("Learning", "/api/v1", learning.router),
    ("Quiz", "/api/v1", quiz.router),
    ("Subscriptions", "/api/v1", subscriptions.router),
    ("Exports", "/api/v1", exports.router),
    ("Admin", "/api/v1", admin.router),
    ("WebSocket", "", websocket.router),
]

table_rows = []

for tag, prefix, router in routers:
    for route in router.routes:
        methods = ",".join(sorted(getattr(route, "methods", ["WS"])))
        path = prefix + getattr(route, "path", "")
        
        # Determine auth and privilege
        auth_req = "No"
        privileges = []
        
        # Check route.dependencies
        for dep in getattr(route, "dependencies", []):
            call = getattr(dep, "dependency", None)
            if call:
                call_name = getattr(call, "__name__", str(call))
                if "get_current" in call_name:
                    auth_req = "Yes"
                if hasattr(call, "privilege_code"):
                    privileges.append(call.privilege_code)
                elif hasattr(call, "__closure__") and call.__closure__:
                    for cell in call.__closure__:
                        try:
                            val = cell.cell_contents
                            if isinstance(val, (tuple, list, set)):
                                for v in val:
                                    if isinstance(v, str) and v.startswith("ET_"):
                                        privileges.append(v)
                            elif isinstance(val, str) and val.startswith("ET_"):
                                privileges.append(val)
                        except Exception:
                            pass

        # Check endpoint signature parameters
        import inspect
        sig = inspect.signature(route.endpoint)
        for param in sig.parameters.values():
            default = param.default
            if hasattr(default, "dependency"):
                dep_call = default.dependency
                dep_name = getattr(dep_call, "__name__", str(dep_call))
                if "get_current" in dep_name:
                    auth_req = "Yes"
                if hasattr(dep_call, "privilege_code"):
                    privileges.append(dep_call.privilege_code)
                elif hasattr(dep_call, "__closure__") and dep_call.__closure__:
                    for cell in dep_call.__closure__:
                        try:
                            val = cell.cell_contents
                            if isinstance(val, (tuple, list, set)):
                                for v in val:
                                    if isinstance(v, str) and v.startswith("ET_"):
                                        privileges.append(v)
                            elif isinstance(val, str) and val.startswith("ET_"):
                                privileges.append(val)
                        except Exception:
                            pass
        
        if privileges:
            auth_req = "Yes"
            
        doc = (inspect.getdoc(route.endpoint) or "").strip().split("\n")[0]
        
        table_rows.append({
            "category": tag,
            "method": methods,
            "path": path,
            "auth": auth_req,
            "privilege": ", ".join(sorted(set(privileges))) if privileges else "-",
            "purpose": doc or route.name
        })

# Sort by category then path
table_rows.sort(key=lambda x: (x["category"], x["path"], x["method"]))

print(f"TOTAL REGISTERED ENDPOINTS: {len(table_rows)}\n")
print(f"| CATEGORY | METHOD | PATH | AUTH REQUIRED | PRIVILEGE REQUIRED | PURPOSE |")
print(f"|---|---|---|---|---|---|")
for r in table_rows:
    print(f"| {r['category']} | {r['method']} | `{r['path']}` | {r['auth']} | `{r['privilege']}` | {r['purpose']} |")
