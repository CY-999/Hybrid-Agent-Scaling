import ast
import sandbox as world


class Runtime(world.AppWorld):
    def execute(self, code, *args, **kwargs):
        return super().execute(normalize(code), *args, **kwargs)


def normalize(code):
    try:
        t = ast.parse(code)
    except SyntaxError:
        return code
    changed = False
    for i, n in enumerate(t.body):
        if (
            isinstance(n, ast.Import)
            and len(n.names) == 1
            and n.names[0].name == "apis"
            and not n.names[0].asname
        ):
            t.body[i] = ast.Pass()
            changed = True
    return ast.unparse(ast.fix_missing_locations(t)) if changed else code


original = world.validate


def validate(code, known, docs, functions):
    return original(
        normalize(code),
        known,
        docs,
        functions
        | {
            "ValueError",
            "Exception",
            "TypeError",
            "KeyError",
            "RuntimeError",
            "IndexError",
        },
    )
