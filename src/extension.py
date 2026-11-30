import json
from agent import path, world, finish, TOOL, FIN, API, msg
from settings import read, save, ROOT


def grade(t, phase):
    prior = path(t, "B", phase)
    tape = read(prior / "tape.json")
    d = path(t, "continue", phase)
    if (d / "grade.json").exists():
        return
    d.mkdir(exist_ok=True, parents=True)
    if len(tape) < 16 or tape[-1]["done"] or tape[-1].get("abstained"):
        save(
            d / "grade.json",
            dict(
                **read(prior / "grade.json"),
                active_extension=False,
                extra_tools=0,
                extra_steps=0,
            ),
        )
        return
    tagphase = phase + "_extension"
    w = world(t, "B", tagphase)

    def execute(m):
        fs = m.get("tool_calls") or []
        o = dict(done=False, observation="Issue exactly one available tool call.")
        if len(fs) == 1:
            fn = fs[0]["function"]
            try:
                x = json.loads(fn["arguments"])
            except ValueError:
                x = {}
            if isinstance(x, dict) and fn["name"] == "finish":
                o = finish(x, w)
            elif (
                isinstance(x, dict)
                and fn["name"] == "execute_python"
                and isinstance(x.get("code"), str)
            ):
                o = w.call("act", code=x["code"])
        return o

    try:
        for i, x in enumerate(tape):
            o = execute(x["message"])
            if o["observation"] != x["observations"][0] or o["done"] != x["done"]:
                save(
                    d / "grade.json",
                    dict(
                        **read(prior / "grade.json"),
                        active_extension=False,
                        extra_steps=0,
                        extra_tools=0,
                        replay_mismatch=i,
                    ),
                )
                return
        requests = [
            v["body"]
            for line in (prior / "api.jsonl").open()
            if (v := json.loads(line))["event"] == "request"
        ]
        hist = requests[-1]["messages"]

        def update(m, o):
            hist.append(m)
            fs = m.get("tool_calls") or []
            for c in fs:
                hist.append(
                    dict(role="tool", tool_call_id=c["id"], content=o["observation"])
                )
            if not fs:
                hist.append(msg("user", o["observation"]))

        update(tape[-1]["message"], o)
        hist.append(
            msg(
                "user",
                "You have up to four additional decisions. Inspect your progress and complete or submit if supported. Do not claim completion if evidence is missing.",
            )
        )
        api = API(d, t)
        rows = []
        for i in range(4):
            m = {k: v for k, v in api.ask(hist, TOOL + [FIN]).items() if v is not None}
            o = execute(m)
            update(m, o)
            rows.append(
                dict(
                    message=m,
                    observations=[o["observation"]],
                    done=o["done"],
                    abstained=o.get("abstained", False),
                )
            )
            if o["done"] or o.get("abstained"):
                break
        save(d / "suffix.json", rows)
        g = w.call("grade")

        def calls(tag):
            return sum(
                1
                for _ in (
                    ROOT
                    / "experiments/outputs"
                    / tag
                    / "tasks"
                    / t
                    / "logs/api_calls.jsonl"
                ).open()
            )

        g.update(
            active_extension=True,
            extra_steps=len(rows),
            extra_tools=calls("hybrid_public_" + tagphase + "_B")
            - calls("hybrid_public_" + phase + "_B"),
        )
        save(d / "grade.json", g)
    finally:
        w.close()
