import json, re


def code(row):
    try:
        return json.loads(row["message"]["tool_calls"][0]["function"]["arguments"])[
            "code"
        ]
    except (IndexError, KeyError, TypeError, ValueError):
        return ""


def failure(obs):
    return any(
        x in obs
        for x in (
            "Restricted Python:",
            "Execution failed.",
            "Invalid tool",
            "No tool action",
            "Submit exactly",
            "Traceback (",
        )
    )


def signals(tape):
    bad = [failure(" ".join(x["observations"])) for x in tape]
    done = bool(tape[-1]["done"])
    return dict(
        done=done,
        tail_errors=sum(bad[-4:]),
        total_errors=sum(bad),
        retry=not done or any(bad[-3:]),
        steps=len(tape),
    )


def rank(tape):
    s = signals(tape)
    return (s["done"], -s["tail_errors"], -s["total_errors"])


def project(tape):
    rows = []
    for i, x in enumerate(tape):
        s = code(x)
        if not s:
            s = str(
                [
                    (c["function"]["name"], c["function"]["arguments"])
                    for c in x["message"].get("tool_calls", [])
                ]
            )
        o = " ".join(x["observations"])
        if (
            "show_account_passwords" in s
            or "password" in o.lower()
            and "account_name" in o
        ):
            o = "[credential retrieval omitted]"
        s = re.sub(r"password\s*=\s*([\x27\x22]).*?\1", "password=REDACTED", s)
        o = re.sub(r"eyJ[A-Za-z0-9_.-]{30,}", "TOKEN", o)

        def clip(v, n):
            return v if len(v) <= n else v[: n // 2] + " [...] " + v[-n // 2 :]

        rows.append(
            dict(step=i, action=clip(s, 600), receipt=clip(o, 850), submitted=x["done"])
        )
    return rows
