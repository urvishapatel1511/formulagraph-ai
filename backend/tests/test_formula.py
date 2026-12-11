import pytest

from app.formula import Ref, XLError, evaluate, formula_shape, parse_formula


def ev(text, cells=None):
    cells = cells or {}
    pf = parse_formula(text)
    assert pf.error is None, pf.error

    def resolve(ref: Ref):
        return cells.get((ref.sheet, ref.c1, ref.r1))

    return evaluate(pf.ast, resolve)


@pytest.mark.parametrize("text,expected", [
    ("=1+2*3", 7), ("=(1+2)*3", 9), ("=-2^2", 4), ("=2^3^2", 64), ("=50%", 0.5),
    ("=IF(1>2,10,20)", 20), ("=MAX(1,5,3)", 5), ("=ROUND(2.345,2)", 2.35),
    ('="a"&"b"', "ab"), ("=IFERROR(1/0,7)", 7), ("=NPV(0.1,110,121)", 200),
])
def test_eval(text, expected):
    assert ev(text) == pytest.approx(expected)


def test_div0():
    with pytest.raises(XLError):
        ev("=1/0")


def test_refs_and_constants():
    pf = parse_formula("='P&L'!B3*1.12+Assumptions!$B$4+SUM(C1:C9)+ROUND(A1,2)")
    sheets = sorted(str(r.sheet) for r in pf.refs)
    assert sheets == ["Assumptions", "None", "None", "P&L"]
    assert pf.constants == [1.12]  # the 2 in ROUND is structural


def test_function_names_are_not_refs():
    pf = parse_formula("=LOG10(A1)")
    assert [r.a1() for r in pf.refs] == ["A1"]


def test_shape_is_position_independent():
    a = parse_formula("=B3*(1+$B$4)")
    b = parse_formula("=C3*(1+$B$4)")
    assert formula_shape(a, 3, 3, "S") == formula_shape(b, 4, 3, "S")
    c = parse_formula("=C3*(1-$B$4)")
    assert formula_shape(a, 3, 3, "S") != formula_shape(c, 4, 3, "S")
