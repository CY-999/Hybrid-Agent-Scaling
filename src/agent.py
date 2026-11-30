import hashlib, json, os, random, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from settings import ROOT, OUT, PACKAGE, read, save
from billing import API
from selection import project, rank

STRONG = (PACKAGE / "config/actor.txt").read_text()


class World:
    def receive(self):
        for line in self.p.stdout:
            if line.startswith("AW8 "):
                return json.loads(line[4:])
        raise RuntimeError("World process terminated: " + str(self.p.wait()))

    def call(self, op, **kw):
        self.p.stdin.write(json.dumps(dict(op=op, **kw)) + "\n")
        self.p.stdin.flush()
        return self.receive()

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=30)


def msg(role, content):
    return dict(role=role, content=content)


def catalog(h):
    text = h["instruction"].lower().replace(" ", "_")
    relevant = [a for a in h["apps"] if a in text or a in ("supervisor", "api_docs")]
    ans = []
    for a in relevant:
        docs = read(ROOT / "data/api_docs/standard" / f"{a}.json")
        ans.append(
            a
            + ": "
            + ", ".join(
                n
                + "("
                + ",".join(
                    p["name"] + ("" if p["required"] else "?") for p in d["parameters"]
                )
                + ")"
                for n, d in docs.items()
            )
        )
    return "\n".join(ans)


TOOL = [
    dict(
        type="function",
        function=dict(
            name="execute_python",
            description="Execute one Python cell in the isolated AppWorld. Variables persist. Only use public apis and ordinary data processing.",
            parameters=dict(
                type="object",
                properties=dict(
                    code=dict(
                        type="string",
                        description="One Python code cell, without markdown",
                    )
                ),
                required=["code"],
            ),
        ),
    )
]
FIN = {
    "type": "function",
    "function": {
        "name": "finish",
        "description": "Submit the resolved result to the supervisor or explicitly leave it unresolved. Use mode action for completed operations, answer when the user asks for a value. Cite an observed result before submitting.",
        "parameters": {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["action", "answer", "unresolved"]},
                "evidence": {"type": "string"},
                "answer": {"type": "string"},
            },
            "required": ["mode", "evidence"],
        },
    },
}


def finish(x, w):
    mode = x.get("mode")
    why = x.get("evidence", "")
    if mode == "unresolved":
        return dict(
            observation="Explicitly unresolved; no completion submitted.",
            done=False,
            abstained=True,
        )
    if not isinstance(why, str) or not why.strip():
        return dict(
            observation="Specify supporting public evidence or choose unresolved.",
            done=False,
        )
    if mode == "action":
        src = "print(apis.supervisor.complete_task())"
    elif mode == "answer" and isinstance(x.get("answer"), str) and x["answer"].strip():
        src = (
            "print(apis.supervisor.complete_task(answer="
            + repr(x["answer"].strip())
            + "))"
        )
    else:
        return dict(
            observation="Answer missing or unsupported mode. No submission.", done=False
        )
    return w.call("act", code=src)


def world(task, arm, phase):
    tag = f"hybrid_public_{phase}_{arm}"
    w = World.__new__(World)
    w.p = subprocess.Popen(
        [sys.executable, str(PACKAGE / "src/world.py"), task, tag, "program"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        env={
            **os.environ,
            "PYTHONWARNINGS": "ignore",
            "PYTHONHASHSEED": "0",
            "IPYTHONDIR": str(ROOT / ".tools/awroot/ipython" / tag / task),
        },
    )
    w.header = w.receive()
    return w


def path(t, a, phase):
    return OUT / phase / t / a


def rollout(t, a, phase):
    d = path(t, a, phase)
    if (d / "grade.json").exists():
        return
    d.mkdir(exist_ok=True, parents=True)
    if (d / "api.jsonl").exists():
        raise RuntimeError("Preserve interrupted rollout " + str(d))
    w = world(t, a, phase)
    try:
        h = w.header
        save(d / "header.json", h)
        hist = [
            msg("system", STRONG),
            msg(
                "user",
                json.dumps(h, ensure_ascii=False)
                + "\nPublic signatures:\n"
                + catalog(h),
            ),
        ]
        api = API(d, t, a == "R")
        rows = []
        for i in range(16):
            if i == 15:
                hist.append(
                    msg(
                        "user",
                        "Final decision. Submit the requested result if supported by your observations. Otherwise choose unresolved. You may use your last Python cell to finish an operation and submit in the same cell.",
                    )
                )
            m = api.ask(hist, TOOL + [FIN])
            m = {k: v for k, v in m.items() if v is not None}
            hist.append(m)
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
            for c in fs:
                hist.append(
                    dict(role="tool", tool_call_id=c["id"], content=o["observation"])
                )
            if not fs:
                hist.append(msg("user", o["observation"]))
            rows.append(
                dict(
                    message={k: v for k, v in m.items() if k != "reasoning_content"},
                    observations=[o["observation"]] * max(1, len(fs)),
                    done=o["done"],
                    abstained=o.get("abstained", False),
                )
            )
            save(d / "tape.json", rows)
            if o["done"] or o.get("abstained"):
                break
        g = w.call("grade")
        save(d / "grade.json", g)
    finally:
        w.close()


def order(t, phase, arms):
    a = list(arms)
    random.Random(
        int(hashlib.sha256((t + phase + arms + "9A").encode()).hexdigest(), 16)
    ).shuffle(a)
    return a


def choose(t, arms, phase):
    d = path(t, "select_" + arms, phase)
    if (d / "pick.json").exists():
        return
    d.mkdir(exist_ok=True, parents=True)
    if (d / "api.jsonl").exists():
        raise RuntimeError("Interrupted selector")
    ordered = order(t, phase, arms)
    q = read(path(t, arms[0], phase) / "header.json")["instruction"]
    tapes = [read(path(t, a, phase) / "tape.json") for a in ordered]
    system = 'Choose the single trajectory that best completed the exact user instruction, using actual public actions and receipts. Check scope, errors, requested side effects, and whether the concise submitted result is correct. All trajectories started from the same state. Return JSON {"choice": zero-based integer, "reason":"short reason"}.'
    m = API(d, t).ask(
        [
            msg("system", system),
            msg(
                "user",
                json.dumps(
                    dict(instruction=q, trajectories=list(map(project, tapes))),
                    ensure_ascii=False,
                ),
            ),
        ],
        temperature=0,
    )
    s = m.get("content") or ""
    try:
        j = json.loads(s[s.index("{") : s.rindex("}") + 1])
        i = j["choice"]
        assert type(i) == int and 0 <= i < len(ordered)
        valid = True
    except (KeyError, ValueError, AssertionError, TypeError):
        i = max(
            range(len(tapes)), key=lambda k: (rank(tapes[k]), -arms.index(ordered[k]))
        )
        valid = False
    save(
        d / "pick.json",
        dict(selected=ordered[i], valid=valid, order=ordered, response=s),
    )


def batch(jobs, fn, workers=8):
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(lambda j: fn(*j), jobs))
