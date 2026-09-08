"""Generate a Postman collection from the API's own OpenAPI schema.

Generated rather than hand-written, for the reason every other derived thing here is: a
collection maintained by hand goes stale the first time an endpoint changes, and it goes stale
silently -- the request still sends, and the failure looks like a bug in the API.

    .venv/bin/python scripts/postman_collection.py            # write the default path
    .venv/bin/python scripts/postman_collection.py --out x.json

Import the file into Postman, then set `token` and `baseUrl` on the collection. Every request
inherits the bearer token from the collection, so there is nothing to paste per request.
"""

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from crawler.presentation.api.app import app  # noqa: E402

DEFAULT_OUT = "docs/postman/telegram-crawler.postman_collection.json"

#: A value for each path parameter, as a collection variable so it is set once at the top
#: rather than edited into a dozen URLs. The defaults are real ids from the corpus where a
#: real one helps, and obvious placeholders where it does not.
PATH_VARS = {
    "channel_id": ("4242092444", "A channel to test against. @indoplaychq, risk 100."),
    "complaint_number": ("4417", "Any positive integer. Yours, not ours."),
    "task_id": ("1", "A queue task id, from GET /api/queue/waiting."),
    "analyst_id": ("1", "From GET /api/analysts."),
    "name": ("complaint-tracker", "A service client name."),
    "session_name": ("session1", "A crawler account's session name."),
    "kind": ("domain", "domain | url | wallet | phone | email | upi | apk_sha256"),
    "worker_id": ("1", "An OCR desktop id, from GET /api/ocr/workers."),
    "launch_id": ("", "From POST /api/launches."),
    "job_row_id": ("", ""),
}

#: Tag -> the folder it becomes, in the order a person works through them. Anything not named
#: here keeps its tag and sorts to the end, so a new router appears rather than disappearing.
FOLDER_ORDER = [
    "meta", "auth", "complaints", "channels", "documents", "corpus", "overview",
    "case", "control", "queue", "crawlers", "progress", "seeds", "operations",
    "analysts", "research",
]


#: Bodies worth writing by hand. The schema knows the shape but not what a good value looks
#: like, and "changeme" as a channel name makes a request that only teaches you what a 400
#: looks like. Keyed on "METHOD path"; anything absent falls back to the schema.
EXAMPLES = {
    "POST /api/complaints": {
        "complaint_number": 4417,
        "channels": ["@mahadev_book_official", "https://t.me/+IuLh62A9WFJkNzJl"],
        "note": "Filed by Cyber Cell, Hyderabad.",
    },
    # The channel exactly as it was filed. That is the key the outbox holds, and the string
    # their callback matches a result on.
    "POST /api/complaints/{complaint_number}/resend": {"channel": "@mahadev_book_official"},
    "POST /api/seeds": {"seed": "@mahadev_book_official"},
    "POST /api/launches": {"target": "@mahadev_book_official"},
    "POST /api/auth/login": {"username": "changeme", "password": "changeme"},
    "POST /api/services": {"name": "complaint-tracker",
                           "description": "The complaint-tracking tool.",
                           "lifetime_days": 365},
    "POST /api/domains/suppress": {"domains": ["t.me"], "reason": "mainstream platform"},
    "POST /api/websites/probe": {"targets": ["example.com"]},
}


def example(schema, defs, depth=0):
    """A value of the right shape for one field, so a request sends rather than 422s."""
    while "$ref" in schema and depth < 8:
        schema = defs[schema["$ref"].split("/")[-1]]
        depth += 1
    for key in ("anyOf", "allOf", "oneOf"):
        if key in schema:
            for alt in schema[key]:
                if alt.get("type") != "null":
                    return example(alt, defs, depth + 1)
    if "default" in schema:
        return schema["default"]
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "integer":
        return max(1, schema.get("minimum", 1))
    if kind == "number":
        return float(max(1, schema.get("minimum", 1)))
    if kind == "boolean":
        return False
    if kind == "array":
        return [example(schema.get("items", {"type": "string"}), defs, depth + 1)]
    if kind == "object":
        required = schema.get("required", [])
        return {k: example(v, defs, depth + 1)
                for k, v in (schema.get("properties") or {}).items() if k in required}
    return "changeme"


def request_for(method, path, op, defs):
    """One Postman request. Path parameters become {{variables}}, not inline literals."""
    url_path = path
    query = []
    for param in op.get("parameters", []):
        name = param["name"]
        if param.get("in") == "path":
            url_path = url_path.replace("{%s}" % name, "{{%s}}" % name)
            continue
        value = param.get("schema", {}).get("default")
        if value is None and param.get("required"):
            value = example(param.get("schema", {"type": "string"}), defs)
        query.append({
            "key": name,
            "value": "" if value is None else str(value),
            # Optional parameters ride along disabled, so every filter is visible and one
            # click away instead of something to look up in the schema.
            "disabled": not param.get("required", False),
            "description": param.get("description", "") or "",
        })

    item = {
        "name": f"{method} {path}",
        "request": {
            "method": method,
            "header": [],
            "url": {
                "raw": "{{baseUrl}}" + url_path
                       + ("?" + "&".join(f"{q['key']}={q['value']}" for q in query
                                         if not q["disabled"]) if any(
                           not q["disabled"] for q in query) else ""),
                "host": ["{{baseUrl}}"],
                "path": [seg for seg in url_path.strip("/").split("/") if seg],
                "query": query,
            },
            "description": (op.get("description") or op.get("summary") or "").strip(),
        },
        "response": [],
    }

    content = (op.get("requestBody") or {}).get("content") or {}
    if "application/json" in content:
        body = EXAMPLES.get(f"{method} {path}")
        if body is None:
            body = example(content["application/json"]["schema"], defs)
        item["request"]["header"].append(
            {"key": "Content-Type", "value": "application/json"})
        item["request"]["body"] = {
            "mode": "raw",
            "raw": json.dumps(body, indent=2, ensure_ascii=False),
            "options": {"raw": {"language": "json"}},
        }
    elif "multipart/form-data" in content:
        item["request"]["body"] = {
            "mode": "formdata",
            "formdata": [{"key": "file", "type": "file", "src": []}],
        }
    return item


def build():
    doc = app.openapi()
    defs = (doc.get("components") or {}).get("schemas") or {}

    folders = {}
    for path, item in sorted(doc["paths"].items()):
        for method, op in item.items():
            tag = (op.get("tags") or ["other"])[0]
            folders.setdefault(tag, []).append(
                request_for(method.upper(), path, op, defs))

    ordered = [t for t in FOLDER_ORDER if t in folders]
    ordered += sorted(t for t in folders if t not in FOLDER_ORDER)

    variables = [
        {"key": "baseUrl", "value": "https://10.244.0.203",
         "description": "No trailing slash. The API lives under /api on this host."},
        {"key": "token", "value": "",
         "description": "A service token (tgc_...) or an analyst session token. "
                        "POST /api/auth/login returns the second."},
    ]
    variables += [{"key": k, "value": v, "description": d}
                  for k, (v, d) in PATH_VARS.items()]

    return {
        "info": {
            "name": "Telegram channel crawler API",
            "description": (
                "Every endpoint this deployment serves, generated from its own OpenAPI "
                "schema by scripts/postman_collection.py.\n\n"
                "Set `token` and `baseUrl` on the collection; every request inherits the "
                "bearer token, so there is nothing to paste per request. Path parameters "
                "are collection variables too -- set `channel_id` once and every request "
                "that needs one uses it.\n\n"
                "Optional query parameters are included but DISABLED, so each filter is one "
                "click away rather than something to look up.\n\n"
                "The certificate is self-signed. Either add it to Postman's certificate "
                "settings, or turn off SSL verification for this host only."
            ),
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "auth": {"type": "bearer",
                 "bearer": [{"key": "token", "value": "{{token}}", "type": "string"}]},
        "variable": variables,
        "item": [{"name": name, "item": folders[name]} for name in ordered],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=DEFAULT_OUT)
    args = parser.parse_args()

    collection = build()
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(collection, indent=2, ensure_ascii=False) + "\n")

    requests = sum(len(f["item"]) for f in collection["item"])
    print(f"{out}: {requests} requests in {len(collection['item'])} folders")


if __name__ == "__main__":
    main()
