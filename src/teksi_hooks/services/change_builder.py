from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..capabilities.conditions import (
    ConditionsCapability,
)
from ..models.canonical_object import (
    CanonicalObject,
    CanonicalObjectIdentity,
)
from ..models.effects import (
    Effect,
    EnforceExistsEffect,
    EnforceNotExistsEffect,
    UpdateAttributeEffect,
)
from ..models.validation import (
    Change,
    ChangeOperation,
)


@dataclass(slots=True)
class ChangeBuilder:
    """
    Builds canonical changes from effects applied to a current object.
    """

    conditions_capability: ConditionsCapability = field(
        default_factory=ConditionsCapability,
    )

    def build(
        self,
        *,
        current_object: CanonicalObject | None,
        effects: tuple[Effect, ...],
    ) -> Change:
        if not effects:
            raise ValueError("At least one effect is required.")

        identity = effects[0].identity

        self._validate_effect_identities(
            identity=identity,
            effects=effects,
        )

        requires_exists = any(
            isinstance(
                effect,
                EnforceExistsEffect,
            )
            for effect in effects
        )

        requires_not_exists = any(
            isinstance(
                effect,
                EnforceNotExistsEffect,
            )
            for effect in effects
        )

        update_effects = tuple(
            effect
            for effect in effects
            if isinstance(
                effect,
                UpdateAttributeEffect,
            )
        )

        self._validate_effect_combination(
            requires_exists=requires_exists,
            requires_not_exists=requires_not_exists,
            update_effects=update_effects,
        )

        old_values: dict[
            str,
            Any,
        ] = (
            {}
            if current_object is None
            else dict(
                current_object.values,
            )
        )

        if requires_not_exists:
            return self._build_not_exists_change(
                identity=identity,
                current_object=current_object,
                old_values=old_values,
            )

        new_values = dict(
            old_values,
        )

        for effect in update_effects:
            new_values[effect.attribute_id] = effect.value

        return self._build_exists_change(
            identity=identity,
            current_object=current_object,
            old_values=old_values,
            new_values=new_values,
        )

    def _build_not_exists_change(
        self,
        *,
        identity: CanonicalObjectIdentity,
        current_object: CanonicalObject | None,
        old_values: dict[
            str,
            Any,
        ],
    ) -> Change:
        """
        Build DELETE or UNCHANGED for a requested absent state.
        """
        if current_object is None:
            return Change(
                identity=identity,
                operation=ChangeOperation.UNCHANGED,
                old_values={},
                new_values={},
            )

        return Change(
            identity=identity,
            operation=ChangeOperation.DELETE,
            old_values=old_values,
            new_values={},
        )

    def _build_exists_change(
        self,
        *,
        identity: CanonicalObjectIdentity,
        current_object: CanonicalObject | None,
        old_values: dict[
            str,
            Any,
        ],
        new_values: dict[
            str,
            Any,
        ],
    ) -> Change:
        """
        Build INSERT, UPDATE, or UNCHANGED for a requested existing state.
        """
        if current_object is None:
            return Change(
                identity=identity,
                operation=ChangeOperation.INSERT,
                old_values={},
                new_values=new_values,
            )

        if self._changed_attributes(
            old_values=old_values,
            new_values=new_values,
        ):
            return Change(
                identity=identity,
                operation=ChangeOperation.UPDATE,
                old_values=old_values,
                new_values=new_values,
            )

        return Change(
            identity=identity,
            operation=ChangeOperation.UNCHANGED,
            old_values=old_values,
            new_values=new_values,
        )

    def _changed_attributes(
        self,
        *,
        old_values: dict[
            str,
            Any,
        ],
        new_values: dict[
            str,
            Any,
        ],
    ) -> tuple[str, ...]:
        """
        Return attributes whose current and requested values differ.

        Equivalence uses canonical value comparison, so decimal/numeric and
        date/datetime representation differences classify as unchanged.
        """

        return tuple(
            attribute_id
            for attribute_id, new_value in new_values.items()
            if not self.conditions_capability.values_equal(
                old_values.get(attribute_id),
                new_value,
            )
        )

    def _validate_effect_identities(
        self,
        *,
        identity: CanonicalObjectIdentity,
        effects: tuple[
            Effect,
            ...,
        ],
    ) -> None:
        """
        Require all effects to target the same canonical object.
        """
        identity_key = identity.key()

        for effect in effects[1:]:
            if effect.identity.key() != identity_key:
                raise ValueError(
                    "ChangeBuilder received effects for different canonical objects."
                )

    def _validate_effect_combination(
        self,
        *,
        requires_exists: bool,
        requires_not_exists: bool,
        update_effects: tuple[
            UpdateAttributeEffect,
            ...,
        ],
    ) -> None:
        """
        Reject contradictory desired-state effects.
        """
        if requires_exists and requires_not_exists:
            raise ValueError(
                "Effects cannot require the same canonical object "
                "both to exist and not to exist."
            )

        if requires_not_exists and update_effects:
            raise ValueError(
                "Attribute updates cannot be combined with an "
                "EnforceNotExistsEffect for the same object."
            )

        updated_attributes: set[str] = set()

        for effect in update_effects:
            if effect.attribute_id in updated_attributes:
                raise ValueError(
                    "Several update effects target canonical "
                    f"attribute {effect.attribute_id!r}."
                )

            updated_attributes.add(
                effect.attribute_id,
            )

    def _apply_effect(
        self,
        values: dict[str, Any],
        effect: Effect,
    ) -> None:
        match effect:
            case UpdateAttributeEffect():
                values[effect.attribute_id] = effect.value

            case EnforceExistsEffect():
                return

            case EnforceNotExistsEffect():
                return

            case _:
                raise TypeError(f"Unsupported effect type: {type(effect)!r}")

    def _object_id(
        self,
        identity: dict[str, Any],
    ) -> str:
        if "obj_id" in identity:
            return str(
                identity["obj_id"],
            )

        if len(identity) == 1:
            return str(next(iter(identity.values())))

        raise ValueError("Cannot derive object_id from identity.")
