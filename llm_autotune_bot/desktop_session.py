"""Opt-in same-user GUI navigation. No text, file or execution commands."""

import json
import os
import time
import uuid
from pathlib import Path


def directory(prefix):
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
    path = root / "App-Verbund" / "Navigation" / prefix
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def desktop(prefix, command, args):
    root = directory(prefix)
    state = root / "current.json"
    if not state.is_file() or abs(time.time() - state.stat().st_mtime) > 10:
        raise ValueError("No current desktop session")
    data = json.loads(state.read_text("utf-8-sig"))
    if command == "ui.state":
        return data
    event = uuid.uuid4().hex
    row = dict(session=data["session"], event_id=event, route=args.get("route", "back"), expires=int(time.time()) + 10)
    dest = root / (event + ".tmp")
    with dest.open("x", encoding="utf8") as out:
        json.dump(row, out)
    os.replace(dest, root / (event + ".request"))
    return dict(route=data["route"], event_id=event, status="queued")


class Navigation:
    def __init__(self):
        self.session = uuid.uuid4().hex
        self.events = []
        self.pending = None

    def poll(self, route, ack, busy):
        if os.getenv("APP_CONTROL_NAVIGATION") != "desktop":
            return None
        folder = directory("llm")
        if self.pending and (self.pending["event_id"] == ack or self.pending["expires"] < time.time()):
            self.events.append(dict(event_id=self.pending["event_id"], status="applied" if ack == self.pending["event_id"] else "expired"))
            self.events = self.events[-20:]
            self.pending = None
        current = dict(route=route, attached=True, session=self.session, events=self.events)
        path = folder / (uuid.uuid4().hex + ".tmp")
        with path.open("x", encoding="utf8") as out:
            json.dump(current, out)
        os.replace(path, folder / "current.json")
        if busy or self.pending:
            return None
        for file in sorted(folder.glob("*.request"), key=lambda p: p.stat().st_mtime):
            try:
                if file.is_symlink() or file.stat().st_size > 1024:
                    continue
                request = json.loads(file.read_text("utf8"))
                if request["session"] == self.session and request["expires"] >= time.time():
                    self.pending = request
                    return request
            except (KeyError, TypeError, ValueError, OSError):
                continue
            finally:
                file.unlink(missing_ok=True)
        return None
