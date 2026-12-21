# petriNet.py

from typing import Optional
import json
import math
import re


_NODE_ID = re.compile(r"([A-Za-z_]*)(\d+)")


def node_sort_key(node_id: str):
    """Natural order for node identifiers: p1, p2, ..., p9, p10 (not p1, p10, p2).

    Used wherever places/transitions are listed as vector or matrix indices
    (marking vectors, Pre/Post/C, semiflows, ST arrays), so that indices match
    the numbering students see in the net.
    """
    match = _NODE_ID.fullmatch(str(node_id))
    if match:
        return (match.group(1), 0, int(match.group(2)), str(node_id))
    return (str(node_id), 1, 0, str(node_id))


def sorted_ids(ids):
    return sorted(ids, key=node_sort_key)
from dataclasses import dataclass, asdict, field

PETRI_NET_TYPES = {
    "Untimed PN",
    "T-timed PN",
    "T-time PN",
    "P-timed PN",
    "Interpreted PN",
}

TIME_DISTRIBUTIONS = {
    "untimed",
    "deterministic",
    "exponential",
}

ARC_TYPES = {
    "regular",
    "reading",
    "inhibitor",
}

CONFLICT_RESOLUTION_TYPES = {
    "probability",
    "priority",
}


@dataclass
class Place:
    id: str
    name: str
    tokens: int = 0
    initial_tokens: int = 0
    x: float = 0.0
    y: float = 0.0

    # Used only for P-timed PN
    time_distribution: str = "untimed"
    mean_time: float = 0.0
    output_function: str = ""
    # Label offset relative to the node; None uses the editor default.
    label_position: Optional[tuple[float, float]] = None
    label_visible: bool = True


@dataclass
class Transition:
    id: str
    name: str
    x: float = 0.0
    y: float = 0.0
    orientation: str = "vertical"

    # Used only for T-timed PN
    time_distribution: str = "untimed"
    mean_time: float = 0.0

    # Used only for T-time PN
    min_time: float = 0.0
    max_time: Optional[float] = None  # None means infinity
    guard: str = "TRUE"
    label_position: Optional[tuple[float, float]] = None
    label_visible: bool = True


@dataclass
class Arc:
    id: str
    source: str
    target: str
    weight: int = 1
    arc_type: str = "regular"
    # Optional cubic-Bezier control points in scene coordinates.
    # Empty list means a straight arc.
    control_points: list[tuple[float, float]] = field(default_factory=list)

@dataclass
class TransitionStructure:
    """
    Cached input/output structure for one transition.

    regular_inputs:
        place_id -> weight, tokens are consumed.

    reading_inputs:
        place_id -> weight, tokens are tested but not consumed.

    inhibitor_inputs:
        place_id -> weight, transition is enabled only if tokens < weight.

    regular_outputs:
        place_id -> weight, tokens are produced.
    """

    regular_inputs: dict[str, int] = field(default_factory=dict)
    reading_inputs: dict[str, int] = field(default_factory=dict)
    inhibitor_inputs: dict[str, int] = field(default_factory=dict)
    regular_outputs: dict[str, int] = field(default_factory=dict)

@dataclass
class ConflictResolutionSet:
    """
    User-defined resolution rule for a set of conflicting transitions.

    resolution_type:
        "probability" or "priority"

    probabilities:
        transition_id -> probability
        Used only when resolution_type == "probability".
        The probabilities of the transitions in transition_ids must sum to 1.

    priorities:
        transition_id -> priority
        Used only when resolution_type == "priority".
        Priority 0 is the highest priority. Larger numbers mean lower priority.
    """

    id: str
    name: str
    transition_ids: list[str] = field(default_factory=list)
    resolution_type: str = "probability"
    probabilities: dict[str, float] = field(default_factory=dict)
    priorities: dict[str, int] = field(default_factory=dict)

class PetriNet:
    """
    Logical model of a Petri net.

    Supported types:
    - Untimed PN
    - T-timed PN
    - T-time PN
    - P-timed PN
    """

    def __init__(self):
        self.net_type = "Untimed PN"
        self.input_variables: list[str] = []
        self.output_variables: list[str] = []

        self.places: dict[str, Place] = {}
        self.transitions: dict[str, Transition] = {}
        self.arcs: dict[str, Arc] = {}

        self.transition_structures: dict[str, TransitionStructure] = {}

        self.conflict_resolution_sets: dict[str, ConflictResolutionSet] = {}

        self._conflict_resolution_counter = 0
        self._place_counter = 0
        self._transition_counter = 0
        self._arc_counter = 0

        # Record of the reductions applied to this net, used to decide which
        # properties of the reduced net can be transferred to the original
        # one (see reduction.py and reachabilityAnalysis.transfer_report).
        # It is cleared by any manual change of structure or initial marking.
        self.reduction_notes: list[dict] = []

    def invalidate_reduction_notes(self):
        self.reduction_notes = []

    # ------------------------------------------------------------
    # Net type
    # ------------------------------------------------------------

    def set_net_type(self, net_type: str):
        if net_type not in PETRI_NET_TYPES:
            raise ValueError(f"Invalid Petri net type: {net_type}")

        self.net_type = net_type

    def is_untimed(self) -> bool:
        return self.net_type == "Untimed PN"

    def is_interpreted(self) -> bool:
        return self.net_type == "Interpreted PN"

    def is_timed(self) -> bool:
        return self.is_t_timed() or self.is_t_time() or self.is_p_timed()

    def is_t_timed(self) -> bool:
        return self.net_type == "T-timed PN"

    def is_t_time(self) -> bool:
        return self.net_type == "T-time PN"

    def is_p_timed(self) -> bool:
        return self.net_type == "P-timed PN"

    def place_timing_allowed(self) -> bool:
        return self.is_p_timed()

    def transition_timing_allowed(self) -> bool:
        return self.is_t_timed()

    def transition_interval_allowed(self) -> bool:
        return self.is_t_time()

    # ------------------------------------------------------------
    # General
    # ------------------------------------------------------------

    def clear(self, reset_type=True):
        self.places.clear()
        self.transitions.clear()
        self.arcs.clear()
        self.transition_structures.clear()
        self.conflict_resolution_sets.clear()
        self.input_variables.clear()
        self.output_variables.clear()

        self._conflict_resolution_counter = 0
        self._place_counter = 0
        self._transition_counter = 0
        self._arc_counter = 0
        self.reduction_notes = []

        if reset_type:
            self.net_type = "Untimed PN"

    # ------------------------------------------------------------
    # Conflict-resolution sets
    # ------------------------------------------------------------

    def _unique_transition_ids(self, transition_ids: list[str]) -> list[str]:
        """
        Removes duplicates while preserving order.
        """
        seen = set()
        result = []

        for transition_id in transition_ids:
            if transition_id not in seen:
                seen.add(transition_id)
                result.append(transition_id)

        return result

    def _validate_conflict_resolution(
            self,
            transition_ids: list[str],
            resolution_type: str,
            probabilities: dict[str, float] | None = None,
            priorities: dict[str, int] | None = None,
    ):
        transition_ids = self._unique_transition_ids(transition_ids)

        if len(transition_ids) < 2:
            raise ValueError("A conflict-resolution set must contain at least two transitions.")

        for transition_id in transition_ids:
            if transition_id not in self.transitions:
                raise ValueError(f"Unknown transition in conflict-resolution set: {transition_id}")

        if resolution_type not in CONFLICT_RESOLUTION_TYPES:
            raise ValueError("Resolution type must be 'probability' or 'priority'.")

        if resolution_type == "probability":
            if probabilities is None:
                raise ValueError("Probabilities must be provided.")

            total = 0.0

            for transition_id in transition_ids:
                probability = float(probabilities.get(transition_id, 0.0))

                if not math.isfinite(probability) or probability < 0:
                    raise ValueError("Probabilities must be greater than or equal to 0.")

                total += probability

            if abs(total - 1.0) > 1e-6:
                raise ValueError("The probabilities in a conflict-resolution set must sum to 1.")

        elif resolution_type == "priority":
            if priorities is None:
                raise ValueError("Priorities must be provided.")

            for transition_id in transition_ids:
                priority = int(priorities.get(transition_id, 0))

                if priority < 0:
                    raise ValueError("Priorities must be greater than or equal to 0.")

    def add_conflict_resolution_set(
            self,
            transition_ids: list[str],
            resolution_type: str,
            probabilities: dict[str, float] | None = None,
            priorities: dict[str, int] | None = None,
            name: str | None = None,
    ) -> str:
        transition_ids = self._unique_transition_ids(transition_ids)

        if resolution_type == "probability" and probabilities is None:
            if len(transition_ids) < 2:
                raise ValueError("A conflict-resolution set must contain at least two transitions.")
            p = 1.0 / len(transition_ids)
            probabilities = {transition_id: p for transition_id in transition_ids}

        if resolution_type == "priority" and priorities is None:
            priorities = {transition_id: 0 for transition_id in transition_ids}

        self._validate_conflict_resolution(
            transition_ids=transition_ids,
            resolution_type=resolution_type,
            probabilities=probabilities,
            priorities=priorities,
        )

        self._conflict_resolution_counter += 1
        conflict_id = f"cr{self._conflict_resolution_counter}"

        if name is None:
            name = conflict_id

        conflict_set = ConflictResolutionSet(
            id=conflict_id,
            name=name,
            transition_ids=transition_ids,
            resolution_type=resolution_type,
            probabilities=probabilities or {},
            priorities=priorities or {},
        )

        self.conflict_resolution_sets[conflict_id] = conflict_set

        return conflict_id

    def update_conflict_resolution_set(
            self,
            conflict_id: str,
            transition_ids: list[str],
            resolution_type: str,
            probabilities: dict[str, float] | None = None,
            priorities: dict[str, int] | None = None,
            name: str | None = None,
    ):
        if conflict_id not in self.conflict_resolution_sets:
            raise ValueError(f"Unknown conflict-resolution set: {conflict_id}")

        transition_ids = self._unique_transition_ids(transition_ids)

        self._validate_conflict_resolution(
            transition_ids=transition_ids,
            resolution_type=resolution_type,
            probabilities=probabilities,
            priorities=priorities,
        )

        conflict_set = self.conflict_resolution_sets[conflict_id]

        conflict_set.transition_ids = transition_ids
        conflict_set.resolution_type = resolution_type
        conflict_set.probabilities = probabilities or {}
        conflict_set.priorities = priorities or {}

        if name is not None:
            conflict_set.name = name

    def delete_conflict_resolution_set(self, conflict_id: str):
        if conflict_id in self.conflict_resolution_sets:
            del self.conflict_resolution_sets[conflict_id]

    def remove_conflict_resolution_sets_containing_transition(self, transition_id: str) -> list[str]:
        """
        Removes all conflict-resolution sets that contain a deleted transition.
        """
        removed_ids = [
            conflict_id
            for conflict_id, conflict_set in self.conflict_resolution_sets.items()
            if transition_id in conflict_set.transition_ids
        ]

        for conflict_id in removed_ids:
            del self.conflict_resolution_sets[conflict_id]

        return removed_ids

    def set_conflict_resolution_sets(self, conflict_sets: list[ConflictResolutionSet]):
        """
        Replaces the current list of conflict-resolution sets.
        Used when importing a model from file.
        """
        self.conflict_resolution_sets.clear()

        for conflict_set in conflict_sets:
            self._validate_conflict_resolution(
                transition_ids=conflict_set.transition_ids,
                resolution_type=conflict_set.resolution_type,
                probabilities=conflict_set.probabilities,
                priorities=conflict_set.priorities,
            )

            self.conflict_resolution_sets[conflict_set.id] = conflict_set

        self._conflict_resolution_counter = self._max_counter(
            self.conflict_resolution_sets.keys(),
            "cr",
        )

    # ------------------------------------------------------------
    # Creation
    # ------------------------------------------------------------

    def add_place(self, x=0.0, y=0.0, name=None, tokens=0) -> str:
        if tokens < 0:
            raise ValueError("The number of tokens cannot be negative.")

        self.invalidate_reduction_notes()
        self._place_counter += 1
        place_id = f"p{self._place_counter}"

        if name is None:
            name = place_id

        self.places[place_id] = Place(
            id=place_id,
            name=name,
            tokens=tokens,
            initial_tokens=tokens,
            x=x,
            y=y,
        )

        return place_id

    def add_transition(self, x=0.0, y=0.0, name=None, orientation="vertical") -> str:
        if orientation not in {"vertical", "horizontal"}:
            raise ValueError("Transition orientation must be 'vertical' or 'horizontal'.")

        self.invalidate_reduction_notes()
        self._transition_counter += 1
        transition_id = f"t{self._transition_counter}"

        if name is None:
            name = transition_id

        self.transitions[transition_id] = Transition(
            id=transition_id,
            name=name,
            x=x,
            y=y,
            orientation=orientation,
        )

        self.rebuild_transition_structures()

        return transition_id

    def add_arc(self, source: str, target: str, weight=1, arc_type="regular", control_points=None) -> str:
        self._validate_arc(source, target, weight, arc_type)

        self.invalidate_reduction_notes()
        self._arc_counter += 1
        arc_id = f"a{self._arc_counter}"

        self.arcs[arc_id] = Arc(
            id=arc_id,
            source=source,
            target=target,
            weight=weight,
            arc_type=arc_type,
            control_points=list(control_points or []),
        )

        self.rebuild_transition_structures()

        return arc_id

    # ------------------------------------------------------------
    # Deletion
    # ------------------------------------------------------------

    def delete_arc(self, arc_id: str):
        if arc_id in self.arcs:
            self.invalidate_reduction_notes()
            del self.arcs[arc_id]
            self.rebuild_transition_structures()

    def delete_place(self, place_id: str) -> list[str]:
        if place_id not in self.places:
            return []

        self.invalidate_reduction_notes()
        incident_arcs = [
            arc_id for arc_id, arc in self.arcs.items()
            if arc.source == place_id or arc.target == place_id
        ]

        for arc_id in incident_arcs:
            if arc_id in self.arcs:
                del self.arcs[arc_id]

        del self.places[place_id]

        self.rebuild_transition_structures()

        return incident_arcs

    def delete_transition(self, transition_id: str) -> list[str]:
        if transition_id not in self.transitions:
            return []

        self.invalidate_reduction_notes()
        incident_arcs = [
            arc_id for arc_id, arc in self.arcs.items()
            if arc.source == transition_id or arc.target == transition_id
        ]

        for arc_id in incident_arcs:
            if arc_id in self.arcs:
                del self.arcs[arc_id]

        del self.transitions[transition_id]

        self.remove_conflict_resolution_sets_containing_transition(transition_id)
        self.rebuild_transition_structures()

        return incident_arcs

    # ------------------------------------------------------------
    # Editing positions
    # ------------------------------------------------------------

    def set_place_position(self, place_id: str, x: float, y: float):
        if place_id in self.places:
            self.places[place_id].x = x
            self.places[place_id].y = y

    def set_transition_position(self, transition_id: str, x: float, y: float):
        if transition_id in self.transitions:
            self.transitions[transition_id].x = x
            self.transitions[transition_id].y = y

    # ------------------------------------------------------------
    # Editing properties
    # ------------------------------------------------------------

    def set_place_properties(
        self,
        place_id: str,
        name: str,
        tokens: int,
        time_distribution: str | None = None,
        mean_time: float | None = None,
    ):
        if place_id not in self.places:
            raise ValueError(f"Unknown place: {place_id}")

        if tokens < 0:
            raise ValueError("The number of tokens cannot be negative.")

        place = self.places[place_id]
        if self.place_timing_allowed():
            if time_distribution is None:
                time_distribution = place.time_distribution

            if mean_time is None:
                mean_time = place.mean_time

            self._validate_time_properties(time_distribution, mean_time)

            place.time_distribution = time_distribution
            place.mean_time = 0.0 if time_distribution == "untimed" else mean_time
        else:
            place.time_distribution = "untimed"
            place.mean_time = 0.0

        if place.initial_tokens != tokens:
            self.invalidate_reduction_notes()
        place.name = name
        place.tokens = tokens
        place.initial_tokens = tokens

    def set_transition_properties(
        self,
        transition_id: str,
        name: str,
        time_distribution: str | None = None,
        mean_time: float | None = None,
        min_time: float | None = None,
        max_time: float | None = None,
    ):
        if transition_id not in self.transitions:
            raise ValueError(f"Unknown transition: {transition_id}")

        transition = self.transitions[transition_id]
        if self.transition_timing_allowed():
            if time_distribution is None:
                time_distribution = transition.time_distribution

            if mean_time is None:
                mean_time = transition.mean_time

            self._validate_time_properties(time_distribution, mean_time)

            transition.time_distribution = time_distribution
            transition.mean_time = 0.0 if time_distribution == "untimed" else mean_time

            transition.min_time = 0.0
            transition.max_time = None

        elif self.transition_interval_allowed():
            if min_time is None:
                min_time = transition.min_time

            max_time_value = max_time

            self._validate_time_interval(min_time, max_time_value)

            transition.min_time = min_time
            transition.max_time = max_time_value

            transition.time_distribution = "untimed"
            transition.mean_time = 0.0

        else:
            transition.time_distribution = "untimed"
            transition.mean_time = 0.0
            transition.min_time = 0.0
            transition.max_time = None

        transition.name = name

    def set_transition_orientation(self, transition_id: str, orientation: str):
        if transition_id not in self.transitions:
            raise ValueError(f"Unknown transition: {transition_id}")

        if orientation not in {"vertical", "horizontal"}:
            raise ValueError("Transition orientation must be 'vertical' or 'horizontal'.")

        self.transitions[transition_id].orientation = orientation

    def add_token(self, place_id: str, amount=1, update_initial=True):
        if place_id not in self.places:
            raise ValueError(f"Unknown place: {place_id}")

        if amount < 0:
            raise ValueError("Token amount must be non-negative.")

        self.places[place_id].tokens += amount

        if update_initial:
            if amount:
                self.invalidate_reduction_notes()
            self.places[place_id].initial_tokens += amount

    def set_tokens(self, place_id: str, tokens: int, update_initial=False):
        if place_id not in self.places:
            raise ValueError(f"Unknown place: {place_id}")

        if tokens < 0:
            raise ValueError("The number of tokens cannot be negative.")

        self.places[place_id].tokens = tokens

        if update_initial:
            if self.places[place_id].initial_tokens != tokens:
                self.invalidate_reduction_notes()
            self.places[place_id].initial_tokens = tokens

    def set_arc_properties(self, arc_id: str, arc_type: str, weight: int):
        if arc_id not in self.arcs:
            raise ValueError(f"Unknown arc: {arc_id}")

        arc = self.arcs[arc_id]
        self._validate_arc(arc.source, arc.target, weight, arc_type)
        if (arc.arc_type, arc.weight) != (arc_type, weight):
            self.invalidate_reduction_notes()

        arc.arc_type = arc_type
        arc.weight = weight

        self.rebuild_transition_structures()

    # ------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------

    def _validate_time_properties(self, time_distribution: str, mean_time: float):
        if time_distribution not in TIME_DISTRIBUTIONS:
            raise ValueError("Invalid time distribution.")

        if not math.isfinite(mean_time) or mean_time < 0:
            raise ValueError("Mean time must be greater than or equal to zero.")

        if time_distribution == "untimed" and mean_time != 0:
            raise ValueError("Mean time must be 0 for untimed nodes.")

    def _validate_time_interval(self, min_time: float, max_time: Optional[float]):
        if not math.isfinite(min_time) or min_time < 0:
            raise ValueError("Minimum firing time must be greater than or equal to 0.")

        if max_time is not None and (not math.isfinite(max_time) or max_time < min_time):
            raise ValueError("Maximum firing time must be greater than or equal to minimum firing time.")

    def _validate_arc(self, source: str, target: str, weight: int, arc_type: str):
        if not isinstance(weight, int) or weight < 1:
            raise ValueError("Arc weight must be greater than or equal to 1.")

        if arc_type not in ARC_TYPES:
            raise ValueError("Invalid arc type.")

        if not self.is_valid_arc(source, target):
            raise ValueError(
                "Invalid Petri-net arc. Only place→transition or transition→place arcs are allowed."
            )

        if arc_type == "inhibitor":
            if not (self.is_place(source) and self.is_transition(target)):
                raise ValueError(
                    "Inhibitor arcs are only allowed from a place to a transition."
                )

    # ------------------------------------------------------------
    # Petri-net structure
    # ------------------------------------------------------------

    def is_place(self, node_id: str) -> bool:
        return node_id in self.places

    def is_transition(self, node_id: str) -> bool:
        return node_id in self.transitions

    def is_valid_arc(self, source: str, target: str) -> bool:
        return (
            self.is_place(source) and self.is_transition(target)
        ) or (
            self.is_transition(source) and self.is_place(target)
        )

    def input_regular_arcs(self, transition_id: str):
        return [
            arc for arc in self.arcs.values()
            if (
                arc.arc_type == "regular"
                and arc.target == transition_id
                and arc.source in self.places
            )
        ]

    def output_regular_arcs(self, transition_id: str):
        return [
            arc for arc in self.arcs.values()
            if (
                arc.arc_type == "regular"
                and arc.source == transition_id
                and arc.target in self.places
            )
        ]

    def reading_arcs(self, transition_id: str):
        return [
            arc for arc in self.arcs.values()
            if (
                arc.arc_type == "reading"
                and (
                    arc.source == transition_id
                    or arc.target == transition_id
                )
            )
        ]

    def inhibitor_arcs(self, transition_id: str):
        return [
            arc for arc in self.arcs.values()
            if (
                arc.arc_type == "inhibitor"
                and arc.target == transition_id
                and arc.source in self.places
            )
        ]

    def place_of_reading_arc(self, arc: Arc) -> str | None:
        if arc.source in self.places:
            return arc.source

        if arc.target in self.places:
            return arc.target

        return None

    # ------------------------------------------------------------
    # Simulation semantics
    # ------------------------------------------------------------

    def enabled_transitions(self) -> list[str]:
        return [
            transition_id for transition_id in self.transitions
            if self.is_enabled(transition_id)
        ]

    def is_enabled(self, transition_id: str) -> bool:
        if transition_id not in self.transitions:
            raise ValueError(f"Unknown transition: {transition_id}")

        structure = self.transition_structure(transition_id)

        # Regular input arcs consume tokens.
        for place_id, weight in structure.regular_inputs.items():
            if self.places[place_id].tokens < weight:
                return False

        # Reading arcs test tokens but do not consume them.
        for place_id, weight in structure.reading_inputs.items():
            if self.places[place_id].tokens < weight:
                return False

        # Inhibitor arcs require tokens < weight.
        for place_id, weight in structure.inhibitor_inputs.items():
            if self.places[place_id].tokens >= weight:
                return False

        return True

    def begin_fire_transition(self, transition_id: str) -> bool:
        """
        First phase of firing:
        removes tokens from regular input places.
        """
        if not self.is_enabled(transition_id):
            return False

        structure = self.transition_structure(transition_id)

        for place_id, weight in structure.regular_inputs.items():
            self.places[place_id].tokens -= weight

        return True

    def complete_fire_transition(self, transition_id: str) -> dict[str, int]:
        """
        Second phase of firing:
        adds tokens to regular output places.

        Returns
        -------
        dict[str, int]
            Number of produced tokens in each output place.
        """
        if transition_id not in self.transitions:
            raise ValueError(f"Unknown transition: {transition_id}")

        structure = self.transition_structure(transition_id)

        produced_tokens = {}

        for place_id, weight in structure.regular_outputs.items():
            self.places[place_id].tokens += weight
            produced_tokens[place_id] = produced_tokens.get(place_id, 0) + weight

        return produced_tokens

    def fire_transition(self, transition_id: str) -> bool:
        if not self.begin_fire_transition(transition_id):
            return False

        self.complete_fire_transition(transition_id)
        return True

    def reset_marking(self):
        for place in self.places.values():
            place.tokens = place.initial_tokens

    def current_marking(self) -> dict[str, int]:
        return {
            place_id: place.tokens
            for place_id, place in self.places.items()
        }

    # ------------------------------------------------------------
    # JSON import/export
    # ------------------------------------------------------------

    def to_dict(self):
        return {
            "net_type": self.net_type,
            "input_variables": self.input_variables.copy(),
            "output_variables": self.output_variables.copy(),
            "places": [asdict(place) for place in self.places.values()],
            "transitions": [asdict(transition) for transition in self.transitions.values()],
            "arcs": [asdict(arc) for arc in self.arcs.values()],
            "conflict_resolution_sets": [
                asdict(conflict_set)
                for conflict_set in self.conflict_resolution_sets.values()
            ],
            **({"reduction_notes": json.loads(json.dumps(self.reduction_notes))}
               if self.reduction_notes else {}),
        }

    @classmethod
    def from_dict(cls, data: dict):
        net = cls()

        net_type = data.get("net_type", "Untimed PN")
        if net_type in PETRI_NET_TYPES:
            net.net_type = net_type

        net.input_variables = list(data.get("input_variables", []))
        net.output_variables = list(data.get("output_variables", []))

        for place_data in data.get("places", []):
            place = Place(**place_data)
            net.places[place.id] = place

        for transition_data in data.get("transitions", []):
            transition = Transition(**transition_data)
            net.transitions[transition.id] = transition

        for arc_data in data.get("arcs", []):
            arc = Arc(**arc_data)
            net._validate_arc(arc.source, arc.target, arc.weight, arc.arc_type)
            net.arcs[arc.id] = arc

        net._place_counter = cls._max_counter(net.places.keys(), "p")
        net._transition_counter = cls._max_counter(net.transitions.keys(), "t")
        net._arc_counter = cls._max_counter(net.arcs.keys(), "a")

        conflict_sets = []

        for conflict_data in data.get("conflict_resolution_sets", []):
            conflict_sets.append(ConflictResolutionSet(**conflict_data))

        net.set_conflict_resolution_sets(conflict_sets)

        net.rebuild_transition_structures()
        net.reduction_notes = json.loads(json.dumps(data.get("reduction_notes", [])))

        return net

    @classmethod
    def from_json(cls, filename: str):
        with open(filename, "r", encoding="utf-8") as file:
            data = json.load(file)

        return cls.from_dict(data)

    def to_json(self, filename: str):
        with open(filename, "w", encoding="utf-8") as file:
            json.dump(self.to_dict(), file, indent=4)

    @staticmethod
    def _max_counter(ids, prefix):
        max_value = 0

        for item_id in ids:
            if item_id.startswith(prefix):
                try:
                    value = int(item_id[len(prefix):])
                    max_value = max(max_value, value)
                except ValueError:
                    pass

        return max_value

    def rebuild_transition_structures(self):
        """
        Rebuilds the cached input/output structures for all transitions.

        This method is called whenever the topology of the Petri net changes:
        - an arc is added;
        - an arc is deleted;
        - an arc type or weight is modified;
        - a place or transition is deleted;
        - a PNML file is loaded.
        """
        self.transition_structures = {
            transition_id: TransitionStructure()
            for transition_id in self.transitions
        }

        for arc in self.arcs.values():
            source_is_place = arc.source in self.places
            target_is_place = arc.target in self.places
            source_is_transition = arc.source in self.transitions
            target_is_transition = arc.target in self.transitions

            if arc.arc_type == "regular":
                if source_is_place and target_is_transition:
                    structure = self.transition_structures[arc.target]
                    structure.regular_inputs[arc.source] = (
                            structure.regular_inputs.get(arc.source, 0) + arc.weight
                    )

                elif source_is_transition and target_is_place:
                    structure = self.transition_structures[arc.source]
                    structure.regular_outputs[arc.target] = (
                            structure.regular_outputs.get(arc.target, 0) + arc.weight
                    )

            elif arc.arc_type == "reading":
                if source_is_place and target_is_transition:
                    structure = self.transition_structures[arc.target]
                    structure.reading_inputs[arc.source] = max(
                            structure.reading_inputs.get(arc.source, 0), arc.weight
                    )

                elif source_is_transition and target_is_place:
                    structure = self.transition_structures[arc.source]
                    structure.reading_inputs[arc.target] = max(
                            structure.reading_inputs.get(arc.target, 0), arc.weight
                    )

            elif arc.arc_type == "inhibitor":
                if source_is_place and target_is_transition:
                    structure = self.transition_structures[arc.target]
                    structure.inhibitor_inputs[arc.source] = min(
                            structure.inhibitor_inputs.get(arc.source, arc.weight), arc.weight
                    )

    def transition_structure(self, transition_id: str) -> TransitionStructure:
        """
        Returns the cached structure of a transition.
        """
        if transition_id not in self.transition_structures:
            self.rebuild_transition_structures()

        return self.transition_structures[transition_id]

