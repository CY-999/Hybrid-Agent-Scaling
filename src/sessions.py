import ast, re
from settings import OUT as V


def mode(q):
    q = q.strip().lower()
    if re.match(r"^(what|who|how (many|much|long)|which)\b", q):
        return "answer"
    if (
        "?" not in q
        and not re.search(
            r"\b(tell me|give me|what is|how many|how much|report to me)\b", q
        )
        and re.search(
            r"\b(send|mark|make|move|arrange|reply|remove|start playing|compress|export|follow|play|disable)\b",
            q,
        )
    ):
        return "action"
    return "unknown"


def backend():
    import normalization as base
    from evidence import Evidence

    w = base.world

    class Sessions(Evidence):
        def __init__(self, env, docs, arm):
            super().__init__(env, docs, arm)
            cached = {}
            call = env.requester.request

            def own_session(app):
                if app not in docs or app in ("supervisor", "api_docs"):
                    raise ValueError("Specify a public app with a user login.")
                if app not in cached:
                    me = call("supervisor", "show_profile")
                    pw = {
                        x["account_name"]: x["password"]
                        for x in call("supervisor", "show_account_passwords")
                    }
                    cached[app] = call(
                        app,
                        "login",
                        username=me["phone_number" if app == "phone" else "email"],
                        password=pw[app],
                    )["access_token"]
                return cached[app]

            env.shell.user_ns["own_session"] = own_session
            kind = mode(env.task.instruction)

            def checked(_app_name, _api_name, **kw):
                a, n = _app_name, _api_name
                if (a, n) == ("supervisor", "complete_task") and kw.get(
                    "status", "success"
                ) == "success":
                    v = kw.get("answer")
                    if kind == "answer" and (
                        v is None or isinstance(v, str) and not v.strip()
                    ):
                        raise ValueError(
                            "This question requires the computed answer; choose unresolved if unavailable."
                        )
                    if kind == "action" and v is not None:
                        raise ValueError(
                            "The requested deliverable is an action. If you have verified completion submit without an answer; otherwise continue or abstain."
                        )
                return call(a, n, **kw)

            env.requester.request = checked

    def validate(code, known, docs, functions):
        tree = ast.parse(code)
        if any(
            isinstance(x, ast.Call)
            and isinstance(x.func, ast.Name)
            and x.func.id == "type"
            and (len(x.args) != 1 or x.keywords)
            for x in ast.walk(tree)
        ):
            raise ValueError("Only unary type for public data is supported.")
        return base.validate(
            code,
            known | {"own_session", "type"},
            docs,
            functions | {"own_session", "type"},
        )

    w.old.METHODS.update(
        "removeprefix removesuffix splitlines rstrip lstrip rfind zfill".split()
    )
    w.validate = validate
    w.AppWorld = base.Runtime
    w.Evidence = Sessions
    w.OUT = V
    w.main()
