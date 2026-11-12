# tests/rhosocial/activerecord_test/rbac/test_rbac_condition.py
"""Unit tests for the ABAC condition parser (no DB needed).

Covers all operators, combinators, fail-closed behavior.
"""

from rhosocial.user.rbac.condition import eval_condition


class TestEquality:
    def test_eq_match(self):
        assert eval_condition("status == active", {"status": "active"}, None)

    def test_eq_mismatch(self):
        assert not eval_condition("status == active", {"status": "draft"}, None)

    def test_neq(self):
        assert eval_condition("status != draft", {"status": "active"}, None)
        assert not eval_condition("status != draft", {"status": "draft"}, None)


class TestNumericComparison:
    def test_gt(self):
        assert eval_condition("level > 5", {"level": 10}, None)
        assert not eval_condition("level > 10", {"level": 10}, None)

    def test_gte(self):
        assert eval_condition("level >= 10", {"level": 10}, None)

    def test_lt(self):
        assert eval_condition("price < 100", {"price": 50}, None)
        assert not eval_condition("price < 50", {"price": 50}, None)

    def test_lte(self):
        assert eval_condition("price <= 50", {"price": 50}, None)

    def test_numeric_string_coercion(self):
        """String attr values are coerced for numeric comparison."""
        assert eval_condition("level > 5", {"level": "10"}, None)


class TestMembership:
    def test_in(self):
        assert eval_condition("dept in [eng, sales, hr]", {"dept": "eng"}, None)
        assert not eval_condition("dept in [eng, sales]", {"dept": "finance"}, None)

    def test_not_in(self):
        assert eval_condition("dept not_in [hr]", {"dept": "eng"}, None)
        assert not eval_condition("dept not_in [hr]", {"dept": "hr"}, None)


class TestExists:
    def test_exists_true(self):
        assert eval_condition("manager exists", {"manager": "bob"}, None)

    def test_exists_false(self):
        assert not eval_condition("manager exists", {}, None)
        assert not eval_condition("manager exists", {"manager": None}, None)


class TestCombinators:
    def test_and(self):
        attrs = {"dept": "eng", "level": 10}
        assert eval_condition(
            "dept == eng and level > 5", attrs, None)
        assert not eval_condition(
            "dept == eng and level > 20", attrs, None)

    def test_or(self):
        attrs = {"dept": "sales", "level": 3}
        assert eval_condition(
            "dept == eng or dept == sales", attrs, None)
        assert not eval_condition(
            "dept == eng or dept == hr", attrs, None)

    def test_parens(self):
        attrs = {"dept": "sales", "level": 10}
        assert eval_condition(
            "(dept == eng or dept == sales) and level > 5", attrs, None)

    def test_nested(self):
        attrs = {"a": 1, "b": 2, "c": 3}
        assert eval_condition(
            "(a == 1 and b == 2) or (c == 99)", attrs, None)


class TestUserReference:
    class FakeUser:
        id = 42

    def test_user_field(self):
        u = self.FakeUser()
        assert eval_condition("user.id == 42", {}, u)

    def test_user_field_neq(self):
        u = self.FakeUser()
        assert eval_condition("user.id != 99", {}, u)


class TestFailClosed:
    def test_unknown_operator(self):
        """Unparseable conditions evaluate to False (fail-closed)."""
        assert not eval_condition("a ~~~ b", {"a": 1}, None)

    def test_empty_string(self):
        assert not eval_condition("", {}, None)

    def test_garbage(self):
        assert not eval_condition("(((", {"x": 1}, None)

    def test_missing_attr_comparison(self):
        """Missing attr resolves to literal string; comparison fails."""
        assert not eval_condition("nonexistent > 5", {"other": 1}, None)
