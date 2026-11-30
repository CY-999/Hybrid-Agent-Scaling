import ast, json

BUILTINS = set(
    "print len str int float bool list set dict tuple sum min max sorted enumerate range zip round abs any all isinstance reversed next iter".split()
)

METHODS = set(
    "get items values keys append extend add update split rsplit strip lower upper title replace startswith endswith join count index sort pop copy setdefault intersection union difference isdigit".split()
)

NODES = set(
    "Module Assign AugAssign Expr Call keyword Name Constant Attribute List Tuple Dict Set Subscript Slice Compare BinOp UnaryOp BoolOp IfExp If For Break Continue Pass While FunctionDef Return Try ExceptHandler Raise ListComp SetComp DictComp GeneratorExp comprehension Lambda arguments arg JoinedStr FormattedValue Load Store Add Sub Mult Div FloorDiv Mod UAdd USub Not And Or Eq NotEq In NotIn Lt LtE Gt GtE Is IsNot".split()
)


def validate(src, known, docs, functions):
    tree = ast.parse(src)
    nodes = list(ast.walk(tree))
    if len(nodes) > 1800:
        raise ValueError("Cell too large")
    names = {
        x.id for x in nodes if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)
    } | {x.arg for x in nodes if isinstance(x, ast.arg)}
    defined = {x.name for x in nodes if isinstance(x, ast.FunctionDef)}
    names |= defined
    if any((n.startswith("_") and n != "_") or n in BUILTINS | {"apis"} for n in names):
        raise ValueError("Reserved assignment")
    for x in nodes:
        if type(x).__name__ not in NODES:
            raise ValueError(f"Unsupported Python construct {type(x).__name__}")
        if isinstance(x, ast.Name) and (
            (x.id.startswith("_") and x.id != "_")
            or x.id not in names | known | BUILTINS | {"apis"}
        ):
            raise ValueError("Unknown variable " + x.id)
        if isinstance(x, ast.Attribute):
            v = x.value
            app = isinstance(v, ast.Name) and v.id == "apis" and x.attr in docs
            endpoint = (
                isinstance(v, ast.Attribute)
                and isinstance(v.value, ast.Name)
                and v.value.id == "apis"
                and x.attr in docs.get(v.attr, {})
            )
            if not (app or endpoint or x.attr in METHODS):
                raise ValueError("Unsupported attribute " + x.attr)
        if isinstance(x, ast.Call) and not (
            isinstance(x.func, ast.Name)
            and x.func.id in BUILTINS | defined | functions
            or isinstance(x.func, ast.Attribute)
            and (
                x.func.attr in METHODS
                or isinstance(x.func.value, ast.Attribute)
                and isinstance(x.func.value.value, ast.Name)
                and x.func.value.value.id == "apis"
            )
        ):
            raise ValueError(
                "Only public app endpoints and data operations may be called"
            )
    functions.update(defined)
    return names


def reply(obj):
    print("AW8 " + json.dumps(obj, ensure_ascii=False, default=str), flush=True)
