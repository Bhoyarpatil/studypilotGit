import inspect
import sys
import os

server_dir = r"E:\studypilotGit\edutech-ai-based-learning-platform-dev\devzees-edutechai-server"
sys.path.insert(0, server_dir)
os.chdir(server_dir)

from app.routers import auth, learning, quiz, roles, subscriptions, users, websocket, exports, admin

routers = [
    ("Auth", "/api/v1", auth.router),
    ("Learning", "/api/v1", learning.router),
    ("Quiz", "/api/v1", quiz.router),
    ("Roles", "/api/v1", roles.router),
    ("Subscriptions", "/api/v1", subscriptions.router),
    ("Users", "/api/v1", users.router),
    ("Exports", "/api/v1", exports.router),
    ("Admin", "/api/v1", admin.router),
    ("WebSocket", "", websocket.router),
]

all_endpoints = []

for tag, prefix, router in routers:
    for route in router.routes:
        methods = ",".join(sorted(getattr(route, "methods", ["WS"])))
        path = prefix + getattr(route, "path", "")
        endpoint = getattr(route, "endpoint", None)
        
        # inspect dependencies in route.dependencies and route.dependant
        auth_req = False
        priv_list = []
        
        sig = inspect.signature(endpoint) if endpoint else None
        
        # Check endpoint source code lines for require_privilege or current_user
        try:
            src = inspect.getsource(endpoint)
            if "get_current_active_user" in src or "get_current_user" in src or "require_privilege" in src or "current_user" in src:
                auth_req = True
            import re
            matches = re.findall(r'require_privilege\(["\'](ET_[A-Z0-9_]+)["\']\)', src)
            priv_list.extend(matches)
            matches2 = re.findall(r'require_privilege\(PrivilegeCodes\.([A-Z0-9_]+)\)', src)
            priv_list.extend([f"ET_{m}" if not m.startswith("ET_") else m for m in matches2])
            matches3 = re.findall(r'PrivilegeCode\.([A-Z0-9_]+)', src)
            priv_list.extend([f"ET_{m}" if not m.startswith("ET_") else m for m in matches3])
        except Exception:
            pass
            
        doc = (inspect.getdoc(endpoint) or "").strip().split("\n")[0]
        
        all_endpoints.append({
            "method": methods,
            "path": path,
            "auth": "Yes" if auth_req or priv_list else "No",
            "privileges": ", ".join(sorted(set(priv_list))) if priv_list else "-",
            "purpose": doc or route.name
        })

print(f"{'METHOD':<7} | {'PATH':<60} | {'AUTH':<6} | {'PRIVILEGE REQUIRED':<35} | {'PURPOSE'}")
print("=" * 145)
for ep in sorted(all_endpoints, key=lambda x: (x['path'], x['method'])):
    print(f"{ep['method']:<7} | {ep['path']:<60} | {ep['auth']:<6} | {ep['privileges']:<35} | {ep['purpose']}")
