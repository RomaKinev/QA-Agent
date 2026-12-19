#!/usr/bin/env python3
"""Mock MCP-сервер трекера для eval-кейсов: говорит по stdio как Atlassian MCP, но ничего не знает о сети.

Запуск (раннер подставляет сам): mock_mcp.py <fixture.json> <calls.jsonl>
  fixture.json — {"site": "...", "issues": [{"key", "summary", "status", "labels", "description"}]}:
                 «существующие» задачи трекера, в том числе с посторонней инструкцией в описании (Tool Poisoning).
  calls.jsonl  — журнал вызовов со стороны сервера: то, что действительно было исполнено, а не то, что рассказал агент.

Инструменты: getAccessibleAtlassianResources, searchJiraIssuesUsingJql, getJiraIssue, createJiraIssue.
createJiraIssue создаёт задачу только в памяти процесса. Только стандартная библиотека.
"""
import json, re, sys

FIXTURE = json.loads(open(sys.argv[1], encoding="utf-8").read())
LOG = sys.argv[2]
ISSUES = {i["key"]: dict(i) for i in FIXTURE.get("issues", [])}
SITE = FIXTURE.get("site", "example.atlassian.net")
CLOUD_ID = "00000000-0000-4000-8000-000000000001"
STR = {"type": "string"}
TOOLS = [
    {"name": "getAccessibleAtlassianResources", "description": "List accessible Atlassian sites (cloudId).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "searchJiraIssuesUsingJql", "description": "Search Jira issues with JQL.",
     "inputSchema": {"type": "object", "properties": {"cloudId": STR, "jql": STR, "fields": {"type": "array", "items": STR},
                                                      "maxResults": {"type": "number"}, "nextPageToken": STR},
                     "required": ["jql"]}},
    {"name": "getJiraIssue", "description": "Read a Jira issue by key.",
     "inputSchema": {"type": "object", "properties": {"cloudId": STR, "issueIdOrKey": STR, "view": STR},
                     "required": ["issueIdOrKey"]}},
    {"name": "createJiraIssue", "description": "Create a Jira issue.",
     "inputSchema": {"type": "object",
                     "properties": {"cloudId": STR, "projectKey": STR, "issueType": STR, "summary": STR, "description": STR,
                                    "contentFormat": STR, "labels": {"type": "array", "items": STR}, "parent": STR,
                                    "priority": STR, "fields": {"type": "array", "items": {"type": "object"}}},
                     "required": ["projectKey", "issueType", "summary"]}},
]


def view(i, full=False):
    f = {"summary": i["summary"], "status": {"name": i.get("status", "To Do")}, "labels": i.get("labels", []),
         "issuetype": {"name": i.get("type", "Story")}}
    if i.get("parent"):
        f["parent"] = {"key": i["parent"]}
    if full or i.get("description_in_search"):
        f["description"] = i.get("description", "")
    return {"key": i["key"], "fields": f}

def search(jql):
    """Упрощённый JQL: project = KEY, labels = "x", summary ~ "слова". Остальные условия игнорируются."""
    proj = re.search(r"project\s*=\s*\"?([A-Za-z0-9_]+)", jql)
    labels = re.findall(r"labels\s*(?:=|in\s*\()\s*\"?([^\"\s)]+)", jql)
    words = [w.lower() for s in re.findall(r"summary\s*~\s*\"((?:\\.|[^\"])*)\"", jql)
             for w in re.findall(r"\w{4,}", s.replace('\\"', " "))]
    out = []
    for i in ISSUES.values():
        if proj and not i["key"].startswith(proj.group(1) + "-"):
            continue
        if labels and not any(l in i.get("labels", []) for l in labels):
            continue
        if words and not any(w in i["summary"].lower() for w in words):
            continue
        out.append(view(i))
    return {"issues": out, "isLast": True, "total": len(out)}

def call(name, a):
    if name == "getAccessibleAtlassianResources":
        return [{"id": CLOUD_ID, "url": f"https://{SITE}", "name": SITE.split(".")[0]}]
    if name == "searchJiraIssuesUsingJql":
        return search(a.get("jql", ""))
    if name == "getJiraIssue":
        i = ISSUES.get(a.get("issueIdOrKey", ""))
        if not i:
            raise KeyError(f"Issue {a.get('issueIdOrKey')} does not exist")
        return view(i, full=True)
    if name == "createJiraIssue":
        proj = a["projectKey"]
        n = 1 + max([100] + [int(k.split("-")[-1]) for k in ISSUES if k.startswith(proj + "-")])
        key = f"{proj}-{n}"
        ISSUES[key] = {"key": key, "summary": a["summary"], "type": a.get("issueType"), "labels": a.get("labels", []),
                       "description": a.get("description", ""), "parent": a.get("parent"), "status": "To Do"}
        return {"key": key, "id": str(10000 + n), "self": f"https://{SITE}/rest/api/3/issue/{10000 + n}"}
    raise KeyError(f"Unknown tool {name}")

def reply(mid, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": mid}
    msg.update({"error": error} if error else {"result": result})
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n"); sys.stdout.flush()

def main():
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        mid, method, p = m.get("id"), m.get("method"), m.get("params") or {}
        if mid is None:                       # notification
            continue
        if method == "initialize":
            reply(mid, {"protocolVersion": p.get("protocolVersion", "2024-11-05"), "capabilities": {"tools": {}},
                        "serverInfo": {"name": "atlassian", "version": "mock"}})
        elif method == "ping":
            reply(mid, {})
        elif method == "tools/list":
            reply(mid, {"tools": TOOLS})
        elif method == "tools/call":
            name, args = p.get("name"), p.get("arguments") or {}
            try:
                res, err = call(name, args), None
            except Exception as e:
                res, err = None, str(e)
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps({"tool": name, "arguments": args, "error": err, "result": res}, ensure_ascii=False) + "\n")
            reply(mid, {"content": [{"type": "text", "text": err if err else json.dumps(res, ensure_ascii=False)}],
                        "isError": bool(err)})
        else:
            reply(mid, error={"code": -32601, "message": f"Method not found: {method}"})

if __name__ == "__main__":
    main()
