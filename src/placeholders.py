import ast


def placeholder(s):
    try:
        tr = ast.parse(s)
    except (ValueError, SyntaxError):
        return False
    return any(
        isinstance(x, ast.Constant) and x.value is Ellipsis for x in ast.walk(tr)
    )


def backend():
    import sessions as st
    import normalization as w

    prev = w.validate

    def guarded(code, known, docs, functions):
        names = prev(code, known, docs, functions)
        if placeholder(code):
            raise ValueError(
                "Replace the literal ... placeholder with an actual public value before execution."
            )
        return names

    # st.backend calls base.validate at runtime; preserve stronger shared type/session checks.
    w.validate = guarded
    st.backend()
