"""Strong, persistent public-AppWorld coding interface; only runtime receipts enter actor messages."""

import ast, json, os, sys
from appworld import AppWorld
from appworld.evaluator import evaluate_task
import python_policy as old
from evidence import Evidence
from settings import ROOT, OUT, read, save

MODULES = {
    "datetime": "datetime date timedelta timezone",
    "collections": "Counter defaultdict deque",
    "math": "ceil floor sqrt isclose",
    "json": "dumps loads",
    "re": "search match fullmatch findall sub split escape",
    "itertools": "chain combinations product",
    "statistics": "mean median",
}


def validate(code, known, docs, functions):
    tree = ast.parse(code)
    aliases = set()
    callables = set()
    for i, x in enumerate(tree.body):
        if (
            isinstance(x, ast.ImportFrom)
            and x.module in MODULES
            and not x.level
            and all(k.name in MODULES[x.module].split() for k in x.names)
        ):
            callables.update(k.asname or k.name for k in x.names)
            tree.body[i] = ast.Pass()
        elif isinstance(x, ast.Import) and all(k.name in MODULES for k in x.names):
            aliases.update(k.asname or k.name for k in x.names)
            tree.body[i] = ast.Pass()
    bind = {
        x.name for x in ast.walk(tree) if isinstance(x, ast.ExceptHandler) and x.name
    }
    # Higher-order callbacks can only receive approved functions, public endpoints or data.
    params = {
        a.arg
        for x in ast.walk(tree)
        if isinstance(x, (ast.Lambda, ast.FunctionDef))
        for a in x.args.args
    }
    if any(
        n.startswith("_") or n in old.BUILTINS | {"apis"}
        for n in aliases | callables | bind
    ):
        raise ValueError("Reserved alias.")
    if any(
        k.arg and k.arg.startswith("_")
        for k in ast.walk(tree)
        if isinstance(k, ast.keyword)
    ):
        raise ValueError("Private keyword.")
    result = old.validate(
        ast.unparse(ast.fix_missing_locations(tree)),
        known | aliases | callables | bind,
        docs,
        functions | params | callables,
    )
    functions.update(
        callables | {x.name for x in ast.walk(tree) if isinstance(x, ast.FunctionDef)}
    )
    return result | aliases | callables


def main():
    t, tag, arm = sys.argv[1:]
    assert arm == "program"
    assert t in read(OUT / "design.json")["tasks"]
    os.environ["APPWORLD_ROOT"] = str(ROOT)
    w = AppWorld(
        t,
        experiment_name=tag,
        load_ground_truth=False,
        timeout_seconds=20,
        max_api_calls_per_interaction=120,
    )
    docs = {
        a: read(ROOT / "data/api_docs/standard" / f"{a}.json")
        for a in w.task.allowed_apps
        if a != "admin"
    }
    evidence = Evidence(w, docs, arm)
    functions = set()
    known = {
        "Exception",
        "ValueError",
        "KeyError",
        "IndexError",
        "TypeError",
        "RuntimeError",
        "StopIteration",
        "ZeroDivisionError",
    }
    old.METHODS.update(
        "strptime strftime fromisoformat isoformat date time total_seconds year month day days weekday symmetric_difference issubset issuperset isdisjoint discard remove intersection_update casefold startswith endswith partition rpartition most_common fromkeys search match fullmatch findall sub group timestamp".split()
    )
    old.METHODS.update(x for v in MODULES.values() for x in v.split())
    old.NODES.update("BitAnd BitOr BitXor Starred Assert USub Invert Pow".split())
    old.BUILTINS.update(
        "map filter all any chr ord repr divmod abs pow slice frozenset".split()
    )
    if arm in ("program", "audit", "contract", "unit"):
        w.shell.user_ns["scan"] = evidence.scan
        functions.add("scan")
        known.add("scan")
    old.reply(
        dict(
            instruction=w.task.instruction,
            date=str(w.task.datetime),
            apps=list(docs),
            profile=w.execute("print(apis.supervisor.show_profile())"),
        )
    )
    for line in sys.stdin:
        q = json.loads(line)
        if q["op"] == "grade":
            w.close()
            g = evaluate_task(t, experiment_name=tag)
            old.reply(
                dict(
                    success=g.success,
                    passed=g.pass_count,
                    total=g.num_tests,
                    app_calls=evidence.calls - 1,
                    events=evidence.events,
                )
            )
            return
        if q["op"] == "end":
            w.close()
            old.reply(True)
            return
        code = q["code"]
        try:
            names = validate(code, known, docs, functions)
            result = w.execute(code)
            known.update(names)
        except (ValueError, SyntaxError) as e:
            result = "Restricted Python: " + str(e)
        old.reply(dict(observation=str(result)[:3600], done=w.task_completed()))
