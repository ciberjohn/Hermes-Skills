#!/usr/bin/env python3
"""No-agent cron: stdout goes to the owner (the cron job's --deliver target), silence means nothing to say.
Counts and ids only. Install next to dbr.py in the profile's scripts/ folder."""
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import dbr  # noqa: E402


def decide(status, seen, now, link):
    """-> (lines, new memory)"""
    seen, lines = dict(seen), []
    if not status.get("dashboard_ready"):
        return lines, seen  # nothing to link to yet
    pending, batches = status["pending"], status["pending"]["batches"]
    new = [b for b in batches if b not in seen.get("batches", [])]
    old = pending["oldest"] and now - pending["oldest"] > 4 * 86400
    if new:
        lines.append(f"Data brokers: {pending['letters']} letter(s) wait for your approval ({', '.join(new)}). {link}")
    elif old and set(batches) - set(seen.get("reminded", [])):
        lines.append(f"Data brokers reminder: {pending['letters']} letter(s) still wait, oldest over 4 days. {link}")
        seen["reminded"] = batches
    seen["batches"] = batches
    keys = [f"{i['id']}:{i['status']}:{i['outcome']}:{int(i['overdue'])}" for i in status["exceptions"]]
    fresh = [k for k in keys if k not in seen.get("exceptions", [])]
    if fresh:
        lines.append(f"Data brokers: {len(fresh)} item(s) need you (failed, void, refused, bounced, ID demand or overdue). {link}/history")
    seen["exceptions"] = keys
    suggested = sorted(i["id"] for i in status.get("identities", []) if i["status"] == "suggested")
    if set(suggested) - set(seen.get("suggested", [])):
        lines.append(f"Data brokers: {len(suggested)} suggested address(es) wait for you to confirm or remove. {LINK}/identities")
    seen["suggested"] = suggested
    week = time.strftime("%G-%V", time.gmtime(now))
    if seen.get("week") != week:
        if not lines and not batches:
            lines.append("Data brokers: alive, nothing waiting.")
        seen["week"] = week
    return lines, seen


def main():
    conf = dbr.settings()
    memory = dbr.config_file().parent / "databrokers-notify.json"
    seen = json.loads(memory.read_text()) if memory.exists() else {}
    try:
        status = dbr.call("/v1/status")
        if "error" in status:
            raise OSError
    except OSError:
        if not seen.get("down"):
            print("Data brokers: the app is not answering on " + conf.get("HOST_LABEL", "its host") + ".")
        seen["down"] = True
        memory.write_text(json.dumps(seen))
        return
    seen.pop("down", None)
    lines, seen = decide(status, seen, time.time(), conf.get("DASHBOARD_URL", "").rstrip("/"))
    memory.write_text(json.dumps(seen))
    if lines:
        print("\n".join(lines))


if __name__ == "__main__":
    main()
