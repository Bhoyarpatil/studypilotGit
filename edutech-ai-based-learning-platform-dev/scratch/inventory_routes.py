import sys
import os

server_dir = r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\devzees-edutechai-server"
sys.path.insert(0, server_dir)
os.chdir(server_dir)

from app.main import create_app
from fastapi.routing import APIRoute
from starlette.routing import WebSocketRoute

app = create_app()

routes_info = []

def extract_routes(route_list, prefix=""):
    for r in route_list:
        if hasattr(r, "routes"):
            new_prefix = prefix + (getattr(r, "prefix", "") or "")
            extract_routes(r.routes, new_prefix)
        elif isinstance(r, APIRoute):
            methods = ",".join(sorted(m for m in r.methods if m not in ("HEAD", "OPTIONS")))
            path = r.path
            name = r.name
            
            auth_required = False
            privileges = []
            
            def check_dep(dep):
                nonlocal auth_required, privileges
                if not dep:
                    return
                call = getattr(dep, "call", None)
                if call:
                    call_name = getattr(call, "__name__", str(call))
                    call_str = str(call)
                    if any(k in call_name.lower() or k in call_str.lower() for k in ["current_user", "auth", "get_current_active_user"]):
                        auth_required = True
                    if hasattr(call, "privilege_code"):
                        privileges.append(call.privilege_code)
                    if hasattr(call, "__closure__") and call.__closure__:
                        for cell in call.__closure__:
                            try:
                                val = cell.cell_contents
                                if isinstance(val, str) and (val.startswith("ET_") or "PRIV" in val):
                                    privileges.append(val)
                            except Exception:
                                pass
                for sub in getattr(dep, "dependencies", []):
                    check_dep(sub)
                    
            check_dep(r.dependant)
            
            doc = (r.endpoint.__doc__ or "").strip().split("\n")[0]
            routes_info.append({
                "type": "HTTP",
                "method": methods,
                "path": path,
                "auth_required": "Yes" if auth_required else "No",
                "privileges": ", ".join(sorted(set(privileges))) if privileges else "-",
                "purpose": doc or name
            })
        elif isinstance(r, WebSocketRoute):
            routes_info.append({
                "type": "WS",
                "method": "WS",
                "path": r.path,
                "auth_required": "Yes",
                "privileges": "ET_INTERACT_LEARNING_SESSION",
                "purpose": (r.endpoint.__doc__ or "").strip().split("\n")[0] or "WebSocket connection"
            })
        else:
            routes_info.append({
                "type": "OTHER",
                "method": "-",
                "path": getattr(r, "path", str(r)),
                "auth_required": "-",
                "privileges": "-",
                "purpose": type(r).__name__
            })

extract_routes(app.routes)

print(f"Total Routes Registered: {len(routes_info)}\n")
print(f"{'TYPE':<5} | {'METHOD':<7} | {'PATH':<60} | {'AUTH':<5} | {'PRIVILEGE':<30} | {'PURPOSE'}")
print("-" * 145)
for r in sorted(routes_info, key=lambda x: (x['path'], x['method'])):
    print(f"{r['type']:<5} | {r['method']:<7} | {r['path']:<60} | {r['auth_required']:<5} | {r['privileges']:<30} | {r['purpose']}")
