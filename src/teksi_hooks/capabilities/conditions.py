from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from math import isfinite
from typing import Any

from ..models.conditions import (
    AllOfCondition,
    AnyOfCondition,
    Condition,
    LocalCondition,
    RemoteCondition,
)


@dataclass(slots=True, frozen=True)
class ConditionEvaluationContext:
    """
    Runtime values available during condition evaluation.

    Conditions should be evaluated against explicit runtime data rather than
    fetching database state directly. This keeps the condition evaluator pure
    and easy to test.
    """

    local_values: Mapping[str, Any] = field(
        metadata={
            "doc": (
                "Values of the object currently being evaluated, keyed by "
                "attribute name."
            )
        },
    )

    remote_values: Mapping[str, Mapping[str, Any]] = field(
        default_factory=dict,
        metadata={
            "doc": (
                "Values of related objects, keyed first by relation name and "
                "then by attribute name."
            )
        },
    )

    context_values: Mapping[str, Any] = field(
        default_factory=dict,
        metadata={
            "doc": (
                "External runtime context values, for example provider id, "
                "dataowner id or organisation id."
            )
        },
    )


@dataclass(slots=True, frozen=True)
class ConditionsCapability:
    """
    Evaluates condition models against runtime values.

    This capability is intentionally stateless. It evaluates logical,
    local and remote conditions using a supplied `ConditionEvaluationContext`.

    It does not fetch related objects itself. Remote values must be provided
    by the caller or by a higher-level evaluator.
    """

    def evaluate(
        self,
        condition: Condition | None,
        context: ConditionEvaluationContext,
    ) -> bool:
        """
        Evaluate a condition against the given runtime context.

        A missing condition is treated as true. This is useful for rules where
        `when` is optional.
        """

        if condition is None:
            return True

        if isinstance(condition, AnyOfCondition):
            return self.evaluate_any(
                condition,
                context,
            )

        if isinstance(condition, AllOfCondition):
            return self.evaluate_all(
                condition,
                context,
            )

        if isinstance(condition, LocalCondition):
            return self.evaluate_local(
                condition,
                context,
            )

        if isinstance(condition, RemoteCondition):
            return self.evaluate_remote(
                condition,
                context,
            )

        raise TypeError(f"Unsupported condition type: {type(condition)!r}")

    def evaluate_any(
        self,
        condition: AnyOfCondition,
        context: ConditionEvaluationContext,
    ) -> bool:
        """
        Evaluate a logical OR condition.
        """

        return any(
            self.evaluate(
                child,
                context,
            )
            for child in condition.conditions
        )

    def evaluate_all(
        self,
        condition: AllOfCondition,
        context: ConditionEvaluationContext,
    ) -> bool:
        """
        Evaluate a logical AND condition.
        """

        return all(
            self.evaluate(
                child,
                context,
            )
            for child in condition.conditions
        )

    def evaluate_local(
        self,
        condition: LocalCondition,
        context: ConditionEvaluationContext,
    ) -> bool:
        """
        Evaluate a condition against the current object values.
        """

        actual_value = context.local_values.get(
            condition.attribute,
        )

        return self.compare(
            actual_value=actual_value,
            operator=condition.operator,
            expected_value=condition.value,
            context=context,
        )

    def evaluate_remote(
        self,
        condition: RemoteCondition,
        context: ConditionEvaluationContext,
    ) -> bool:
        """
        Evaluate a condition against a related object.

        The related object values must be present in
        `context.remote_values[condition.relation]`.
        """

        related_values = context.remote_values.get(
            condition.relation,
        )

        if related_values is None:
            return False

        actual_value = related_values.get(
            condition.attribute,
        )

        return self.compare(
            actual_value=actual_value,
            operator=condition.operator,
            expected_value=condition.value,
            context=context,
        )

    def compare(
        self,
        actual_value: Any,
        operator: str,
        expected_value: Any,
        context: ConditionEvaluationContext,
    ) -> bool:
        """
        Compare an actual value using the configured operator.

        Supported operators should mirror the YAML condition DSL.
        """

        match operator:
            case "equals":
                return self.values_equal(actual_value, expected_value)

            case "not_equals":
                return not self.values_equal(actual_value, expected_value)

            case "is_null":
                return actual_value is None

            case "is_not_null":
                return actual_value is not None

            case "in":
                return any(
                    self.values_equal(actual_value, member)
                    for member in self._as_collection(expected_value)
                )

            case "not_in":
                return not any(
                    self.values_equal(actual_value, member)
                    for member in self._as_collection(expected_value)
                )

            case "equals_context":
                return self.values_equal(
                    actual_value,
                    context.context_values.get(
                        expected_value,
                    ),
                )

            case _:
                raise ValueError(f"Unsupported condition operator: {operator!r}")

    def _as_collection(
        self,
        value: Any,
    ) -> tuple[Any, ...]:
        """
        Normalize a condition value to a tuple for `in` and `not_in`.

        Strings are treated as scalar values, not as iterables.
        """

        if value is None:
            return ()

        if isinstance(value, str):
            return (value,)

        if isinstance(value, tuple):
            return value

        if isinstance(value, list):
            return tuple(value)

        if isinstance(value, set):
            return tuple(value)

        return (value,)

    def values_equal(
        self,
        left: Any,
        right: Any,
    ) -> bool:
        """
        Compare one current (live) value against one incoming (quarantine)
        value under canonical equivalence rules.

        Symmetric: values_equal(a, b) == values_equal(b, a).
        """

        if left is None or right is None:
            return left is None and right is None

        if type(left) is type(right):
            return left == right

        left_number = self._comparable_number(
            left,
        )

        if left_number is not None:
            right_number = self._comparable_number(
                right,
            )

            return right_number is not None and left_number == right_number

        left_timestamp = self._comparable_timestamp(
            left,
        )

        if left_timestamp is not None:
            right_timestamp = self._comparable_timestamp(
                right,
            )

            if right_timestamp is None:
                return False

            if (left_timestamp.tzinfo is None) != (right_timestamp.tzinfo is None):
                return False

            return left_timestamp == right_timestamp

        return left == right

    def _comparable_number(
        self,
        value: Any,
    ) -> Decimal | None:
        """
        Return the value as Decimal when it belongs to the numeric family.

        Booleans are excluded: bool is an int subclass but semantically a
        distinct domain. Non-finite floats have no exact Decimal
        representation and are treated as outside the family.
        """

        if isinstance(
            value,
            bool,
        ):
            return None

        if isinstance(
            value,
            Decimal,
        ):
            return value

        if isinstance(
            value,
            int,
        ):
            return Decimal(
                value,
            )

        if isinstance(
            value,
            float,
        ):
            if not isfinite(value):
                return None

            return Decimal(
                repr(value),
            )

        return None

    def _comparable_timestamp(
        self,
        value: Any,
    ) -> datetime | None:
        """
        Return the value as datetime when it belongs to the temporal family.

        A bare date is promoted to midnight of that day.
        """

        if isinstance(
            value,
            datetime,
        ):
            return value

        if isinstance(
            value,
            date,
        ):
            return datetime.combine(
                value,
                time.min,
            )

        return None
