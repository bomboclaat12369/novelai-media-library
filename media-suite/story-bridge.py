"""Local chat bridge for Mode → NovelAI Writing. Run --help for the commands."""
import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("The Suite moved. Reopen it and run the command again.")


class Desk:
    def __init__(self, profile):
        port = json.loads((profile / "chrome-ports.json").read_text(encoding="utf-8-sig"))[0]
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError("The Suite has no valid local port.")
        self.origin = f"http://127.0.0.1:{port}"
        self.http = build_opener(ProxyHandler({}), LocalOnly())
        session = Request(self.origin + "/api/session", headers={"X-Suite-Request": "session"})
        with self.http.open(session, timeout=5) as response:
            info = json.load(response)
            self.token = info["token"]
            self.version = info["version"]

    def call(self, action, **data):
        return self.post("writing/" + action, data, timeout=870 if action == 'generate' else 145)

    def post(self, path, data, timeout=10):
        req = Request(self.origin + "/api/" + path, json.dumps(data, ensure_ascii=False).encode(),
                      headers={"Origin": self.origin, "X-Suite-Request": self.token, "Content-Type": "application/json"})
        with self.http.open(req, timeout=timeout) as response:
            return json.load(response)

    def update_launcher(self, profile):
        # Start once. A dropped connection during the restart is never a
        # reason to submit another update or acknowledge on behalf of a tab.
        run = self.post("updates/launcher", {})
        end = time.monotonic() + 200
        while time.monotonic() < end:
            if run["phase"] in ("done", "deferred", "error"):
                return {"version": self.version, **run}
            time.sleep(1)
            try:
                current = Desk(profile)
                if current.version != self.version:
                    return {"phase": "restarted", "version": current.version}
                status = current.post("updates/launcher-status", {})
                if status["id"] != run["id"]:
                    raise ValueError("The active Suite update changed. Check its status before continuing.")
                run = status
            except (URLError, TimeoutError, ConnectionError):
                continue
        raise ValueError("The Suite update could not be confirmed. Check Mode → Updates.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile", type=Path, default=Path(os.environ["LOCALAPPDATA"]) / "NovelAI Media Suite")
    sub = p.add_subparsers(dest="command", required=True)
    update = sub.add_parser("update-suite", help="Install a verified launcher update in the background after every open tab agrees")
    update.add_argument("--stage-only", action="store_true", help="Verify and download for the next launch without restarting any open tab")
    sub.add_parser("status", help="Show setup and draft IDs without printing prose").add_argument("--page")
    context = sub.add_parser("context", help="Save accepted context and its revision for planning")
    context.add_argument("--page")
    context.add_argument("--offset", type=int, help="UTF-16 insertion offset in the passage")
    context.add_argument("--block-index", type=int, help="Number of instruction boxes preceding the cursor")
    context.add_argument("--marked", action="store_true", help="Use the writer's saved chat position")
    context.add_argument("--direction-file", type=Path, help="Include Lorebook keys mentioned in the planned scene")
    context.add_argument("--out", type=Path, required=True)
    sub.add_parser("plan", help="Queue a private plan JSON without generating").add_argument("file", type=Path)
    sub.add_parser("generate", help="Send one explicitly requested generation to NovelAI").add_argument("id")
    response = sub.add_parser("response", help="Save the original response and its generation context for review")
    response.add_argument("id")
    response.add_argument("--out", type=Path, required=True)
    deliver = sub.add_parser("deliver", help="Put a reviewed response into the open editor as a draft")
    deliver.add_argument("id")
    deliver.add_argument("--note-file", type=Path)
    deliver.add_argument("--text-file", type=Path, help="Optional edited draft; original output is retained")
    args = p.parse_args()
    desk = Desk(args.profile)
    if args.command == "update-suite":
        if args.stage_only:
            return {"version": desk.version, **desk.post("updates/launcher-stage", {}, timeout=200)}
        return desk.update_launcher(args.profile)
    if args.command == "status":
        s = desk.call("snapshot", page=args.page)
        return {k: s[k] for k in ("configured", "page", "storyVersion", "contextVersion", "loreCount", "incomingPage", "pilotAt")} | {
            "mark": s.get("mark"), "connection": "website" if s.get("websiteEnabled") else "api",
            "website": desk.call("web-status") if s.get("websiteEnabled") else None,
            "jobs": [{k: j[k] for k in ("id", "phase", "base")} for j in s["jobs"]]}
    if args.command in ("context", "response"):
        if args.command == "response":
            data = desk.call("response", id=args.id)
        else:
            point = {"page": args.page, "offset": args.offset, "blockIndex": args.block_index}
            if args.marked:
                point = desk.call("snapshot").get("mark")
                if not point:
                    raise ValueError("Mark the cursor for chat in the current manuscript first.")
            direction = args.direction_file.read_text(encoding="utf-8-sig") if args.direction_file else ""
            data = desk.call("context", **point, direction=direction)
            if args.marked and point["base"] != data["storyVersion"]:
                raise ValueError("The manuscript changed. Mark the cursor again.")
        args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"file": str(args.out), "revision": data.get("storyVersion", data.get("base"))}
    if args.command == "plan":
        plan = json.loads(args.file.read_text(encoding="utf-8-sig"))
        data = {k: plan[k] for k in ("page", "base", "direction")}
        data.update({k: plan[k] for k in ("id", "intent", "parent", "lore", "evidence", "contextVersion", "offset", "blockIndex") if k in plan})
        if "carry" in plan:
            if tuple(map(int, desk.version.split("."))) < (1,9,2):
                raise ValueError("Update Media Suite before continuing a reviewed draft.")
            if not plan.get("parent") or not isinstance(plan["carry"],str) or not plan["carry"].strip():
                raise ValueError("A continuation requires the parent review ID and its reviewed prose.")
            data["carry"] = plan["carry"]
        data.setdefault("id", uuid.uuid4().hex)
        return desk.call("plan", **data, chatReview=True)
    if args.command == "generate":
        result = desk.call("generate", id=args.id)
        if result.get("error"):
            raise ValueError(result["error"])
        return result
    return desk.call("deliver", id=args.id, note=args.note_file.read_text(encoding="utf-8-sig") if args.note_file else None,
                     text=args.text_file.read_text(encoding="utf-8-sig") if args.text_file else None)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=True))
    except HTTPError as error:
        try:
            message = json.load(error).get("error")
        except ValueError:
            message = None
        sys.exit(message or f"The local Suite returned HTTP {error.code}. Check Mode → Updates.")
    except (URLError, FileNotFoundError, TimeoutError) as error:
        sys.exit(f"Open Media Suite and check the local file paths. {error}")
    except (ValueError, KeyError, OSError) as error:
        sys.exit(str(error))
