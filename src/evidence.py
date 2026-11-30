"""Public-query completeness and pre/post reconciliation. No benchmark evaluator imports."""

import json
from collections import defaultdict

OPS = {
    ("spotify", "follow_artist"): "artist_id",
    ("spotify", "like_song"): "song_id",
    ("spotify", "download_song"): "song_id",
    ("phone", "delete_text_message"): "text_message_id",
    ("phone", "delete_voice_message"): "voice_message_id",
}


class Evidence:
    def __init__(self, w, docs, arm):
        self.w = w
        self.docs = docs
        self.arm = arm
        self.checked = False
        self.phase = None
        self.events = []
        self.reads = []
        self.calls = 0
        original = w.requester.request

        def tracked(_app_name, _api_name, **args):
            meta = docs.get(_app_name, {}).get(_api_name, {})
            if self.phase and meta.get("method") != "GET":
                raise ValueError("Only public GET endpoints may supply evidence.")
            if (
                arm == "check"
                and (_app_name, _api_name) == ("supervisor", "complete_task")
                and not self.checked
            ):
                self.checked = True
                self.events.append({"action": "check"})
                return {
                    "review": "Before finishing, independently recheck goal, scope, completeness and side effects. Repair if needed, then call complete_task again."
                }
            out = original(_app_name, _api_name, **args)
            if args.get("track", True):
                self.calls += 1
                if self.phase:
                    params = {p["name"]: p.get("default") for p in meta["parameters"]}
                    sig = {
                        k: args.get(k, v)
                        for k, v in params.items()
                        if k != "page_index"
                    }
                    index = (
                        args.get("page_index", 0) if "page_index" in params else None
                    )
                    self.reads.append(
                        (
                            _app_name,
                            _api_name,
                            json.dumps(sig, sort_keys=True),
                            index,
                            out,
                        )
                    )
            return out

        w.requester.request = tracked

    def scan(self, app, name, **kwargs):
        meta = self.docs[app][name]
        params = {p["name"]: p for p in meta["parameters"]}
        if (
            meta["method"] != "GET"
            or "page_index" not in params
            or "page_index" in kwargs
        ):
            raise ValueError(
                "scan needs a paginated public GET and manages page_index."
            )
        rows = []
        seen = set()
        for i in range(60):
            page = self.w.requester.request(app, name, **kwargs, page_index=i)
            if not isinstance(page, list):
                raise ValueError("Expected a list of records.")
            if not page:
                return rows
            h = json.dumps(page, sort_keys=True)
            if h in seen:
                raise ValueError("Repeated page. Enumeration unresolved.")
            seen.add(h)
            rows.extend(page)
        raise ValueError("No empty terminal page within limit.")
