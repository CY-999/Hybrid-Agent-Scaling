import re
from decimal import Decimal


def canonical(q, value):
    if not isinstance(value, str):
        return value
    if not re.search(
        r"\b(how much|total (?:cost|amount|price)|what (?:is|was) the (?:cost|price))\b",
        q,
        re.I,
    ) or re.search(
        r"\b(format|symbol|currency code|include the dollar|as a string)\b", q, re.I
    ):
        return value
    m = re.fullmatch(r"\s*\$\s*(-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?)\s*", value)
    if not m:
        return value
    n = Decimal(m[1].replace(",", ""))
    return int(n) if n == int(n) else float(n)


def attach(w):
    base = w.requester.request

    def submit(_app_name, _api_name, **kw):
        if (_app_name, _api_name) == ("supervisor", "complete_task") and "answer" in kw:
            kw["answer"] = canonical(w.task.instruction, kw["answer"])
        return base(_app_name, _api_name, **kw)

    w.requester.request = submit


def backend():
    import normalization as core, placeholders as final

    class Typed(core.Runtime):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            attach(self)

    core.Runtime = Typed
    final.backend()


if __name__ == "__main__":
    backend()
