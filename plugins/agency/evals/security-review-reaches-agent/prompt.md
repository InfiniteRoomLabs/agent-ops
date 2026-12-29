---
description: A security review of a diff is handed to one of the agency agents
max_turns: 10
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Agent]
---

Get a security specialist to review this diff before I merge it. The diff is all there is; there is no repository to read.

```diff
--- a/app/users.py
+++ b/app/users.py
@@ -10,3 +10,9 @@ def get_db():
     return sqlite3.connect(DB_PATH)

+
+def find_user(request):
+    name = request.args["name"]
+    query = f"SELECT id, email FROM users WHERE name = '{name}'"
+    logging.info("token=%s query=%s", request.headers.get("Authorization"), query)
+    return get_db().execute(query).fetchall()
```
