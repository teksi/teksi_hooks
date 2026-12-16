from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from math import isfinite
from typing import Any


def values_equal(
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

    left_number = comparable_number(
        left,
    )

    if left_number is not None:
        right_number = comparable_number(
            right,
        )

        return right_number is not None and left_number == right_number

    left_timestamp = comparable_timestamp(
        left,
    )

    if left_timestamp is not None:
        right_timestamp = comparable_timestamp(
            right,
        )

        if right_timestamp is None:
            return False

        if (left_timestamp.tzinfo is None) != (right_timestamp.tzinfo is None):
            return False

        return left_timestamp == right_timestamp

    return left == right


def comparable_number(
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


def comparable_timestamp(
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

    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None

    return None


class Condition:
    """
    Base marker class for rule conditions.

    Conditions are predicates used to restrict when an authorization rule
    applies. Concrete condition classes describe how values are read and
    compared during rule evaluation.
    """


@dataclass(slots=True, frozen=True)
class AnyOfCondition(Condition):
    """
    Composite condition that is true if at least one child condition is true.

    This represents a logical OR between the contained conditions.
    """

    conditions: tuple[Condition, ...] = field(
        metadata={"doc": ("Conditions of which at least one must evaluate to true.")},
    )


@dataclass(slots=True, frozen=True)
class AllOfCondition(Condition):
    """
    Composite condition that is true only if all child conditions are true.

    This represents a logical AND between the contained conditions.
    """

    conditions: tuple[Condition, ...] = field(
        metadata={"doc": ("Conditions that must all evaluate to true.")},
    )


@dataclass(slots=True, frozen=True)
class LocalCondition(Condition):
    """
    Condition evaluated against the current object.

    A local condition reads an attribute from the object currently being
    validated and compares it using the configured operator and optional
    value.
    """

    attribute: str = field(
        metadata={"doc": ("Name of the local attribute to evaluate.")},
    )

    operator: str = field(
        metadata={
            "doc": (
                "Comparison operator to apply, for example `equals`, "
                "`is_null`, `in` or `equals_context`."
            )
        },
    )

    value: str | None = field(
        default=None,
        metadata={
            "doc": (
                "Optional comparison value. Some operators, such as "
                "`is_null`, may not require a value."
            )
        },
    )


@dataclass(slots=True, frozen=True)
class RemoteCondition(Condition):
    """
    Condition evaluated against a related object.

    A remote condition follows a relation from the current object, reads an
    attribute on the related object and compares it using the configured
    operator and optional value.
    """

    relation: str = field(
        metadata={"doc": ("Name of the relation used to reach the related object.")},
    )

    attribute: str = field(
        metadata={"doc": ("Name of the attribute on the related object to evaluate.")},
    )

    operator: str = field(
        metadata={
            "doc": (
                "Comparison operator to apply, for example `equals`, "
                "`is_null`, `in` or `equals_context`."
            )
        },
    )

    value: str | None = field(
        default=None,
        metadata={
            "doc": (
                "Optional comparison value. Some operators may not require a value."
            )
        },
    )
