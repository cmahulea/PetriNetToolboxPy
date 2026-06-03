# simulation.py

from dataclasses import dataclass
from pathlib import Path
from datetime import datetime
import random

from petriNet import PetriNet


BREAKPOINT_FIRINGS = "firings"
BREAKPOINT_SIMULATION_TIME = "simulation_time"
BREAKPOINT_TOKENS_IN_PLACE = "tokens_in_place"


@dataclass
class BreakpointConfig:
    """
    Configuration of the simulation stopping condition.
    """

    mode: str = BREAKPOINT_FIRINGS

    # Used when mode == BREAKPOINT_FIRINGS
    max_firings: int = 1000

    # Used when mode == BREAKPOINT_SIMULATION_TIME
    final_time: float = 1000.0

    # Used when mode == BREAKPOINT_TOKENS_IN_PLACE
    place_id: str | None = None
    target_arrived_tokens: int = 1


class PetriNetSimulation:
    """
    Simulation object independent of the graphical interface.

    It supports:
    - complete one-step firing via step();
    - two-phase firing via begin_step() and complete_step();
    - deterministic random traces using an explicit seed;
    - configurable breakpoints.
    """

    def __init__(self, net: PetriNet, seed: int = 100):
        self.net = net
        self.seed = seed
        self.rng = random.Random(self.seed)

        self.step_counter = 0
        self.simulation_time = 0.0

        self.last_fired_transition = None
        self.pending_transition = None

        self.arrived_tokens_by_place: dict[str, int] = {}

        self.transition_firing_counts: dict[str, int] = {}
        self.initialize_transition_firing_counts()

        self.breakpoint = BreakpointConfig()

        self.log_enabled = False
        self.log_file_path: str | None = None
        self.log_model_name = "newPN.xml"
        self._log_initialized = False

    # ------------------------------------------------------------
    # Transition firing counters
    # ------------------------------------------------------------

    def initialize_transition_firing_counts(self):
        """
        Initializes the number of firings of each transition to zero.
        """
        self.transition_firing_counts = {
            transition_id: 0
            for transition_id in self.net.transitions
        }

    def increment_transition_firing_count(self, transition_id: str):
        """
        Increments the firing counter of one transition.
        """
        if transition_id not in self.transition_firing_counts:
            self.transition_firing_counts[transition_id] = 0

        self.transition_firing_counts[transition_id] += 1

    def transition_firing_count_rows(self):
        """
        Returns rows with transition id, transition label and number of firings.
        """
        rows = []

        for transition_id in sorted(self.net.transitions.keys()):
            transition = self.net.transitions[transition_id]
            count = self.transition_firing_counts.get(transition_id, 0)

            rows.append(
                {
                    "transition_id": transition_id,
                    "label": transition.name,
                    "firings": count,
                }
            )

        return rows

    # ------------------------------------------------------------
    # Log file
    # ------------------------------------------------------------

    def ordered_place_ids(self) -> list[str]:
        """
        Returns the place identifiers in a stable order.

        This order defines the coordinates of the marking vector.
        """
        return sorted(self.net.places.keys())

    def ordered_transition_ids(self) -> list[str]:
        """
        Returns the transition identifiers in a stable order.
        """
        return sorted(self.net.transitions.keys())

    def format_place_order(self) -> str:
        """
        Returns the place order used in the marking vector.
        """
        parts = []

        for index, place_id in enumerate(self.ordered_place_ids(), start=1):
            place = self.net.places[place_id]
            parts.append(f"{index}:{place.name}({place_id})")

        return ", ".join(parts)

    def format_marking_vector(self, index: int) -> str:
        """
        Returns the current marking as m_index = [x1 x2 ... xn].

        The vector dimension is the number of places.
        """
        values = []

        for place_id in self.ordered_place_ids():
            values.append(str(self.net.places[place_id].tokens))

        return f"m_{index} = [" + " ".join(values) + "]"

    def configure_log_file(
            self,
            enabled: bool,
            log_file_path: str | None = None,
            model_name: str = "newPN.xml",
    ):
        """
        Configures whether a simulation log file is created.

        The log file is recreated when:
        - the simulation is reset;
        - the editor switches from drawing mode to simulation mode.
        """
        self.log_enabled = enabled
        self.log_file_path = log_file_path
        self.log_model_name = model_name
        self._log_initialized = False

    def delete_log_file(self):
        if not self.log_file_path:
            return

        path = Path(self.log_file_path)

        if path.exists():
            path.unlink()

    def initialize_log_file(self):
        """
        Deletes the previous log file and writes a new header.
        """
        if not self.log_enabled or not self.log_file_path:
            return

        self.delete_log_file()

        path = Path(self.log_file_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        with path.open("w", encoding="utf-8") as file:
            file.write("Petri net simulation log\n")
            file.write("========================\n\n")

            file.write(f"Model name: {self.log_model_name}\n")
            file.write(f"Generated at: {datetime.now().isoformat(timespec='seconds')}\n")
            file.write(f"Petri net type: {self.net.net_type}\n")
            file.write(f"Timed model: {'no' if self.net.is_untimed() else 'yes'}\n")
            file.write(f"Number of places: {len(self.net.places)}\n")
            file.write(f"Number of transitions: {len(self.net.transitions)}\n")
            file.write(f"Number of arcs: {len(self.net.arcs)}\n")
            file.write(f"Seed: {self.seed}\n")
            file.write(f"{self.breakpoint_description()}\n\n")

            file.write("Place order used in marking vectors:\n")
            file.write(self.format_place_order())
            file.write("\n\n")

            file.write("Initial marking:\n")
            file.write(self.format_marking_vector(0))
            file.write("\n\n")

            file.write("Trace:\n")

        self._log_initialized = True

    def ensure_log_initialized(self):
        if self.log_enabled and self.log_file_path and not self._log_initialized:
            self.initialize_log_file()

    def format_marking(self) -> str:
        """
        Returns the current marking in a stable textual format.
        """
        parts = []

        for place_id in sorted(self.net.places):
            place = self.net.places[place_id]
            parts.append(f"{place.name}({place_id})={place.tokens}")

        return ", ".join(parts)

    def write_log_firing(self, transition_id: str):
        """
        Appends one firing event and the resulting marking vector to the log file.
        """
        if not self.log_enabled or not self.log_file_path:
            return

        self.ensure_log_initialized()

        transition = self.net.transitions.get(transition_id)
        transition_name = transition.name if transition is not None else transition_id

        with Path(self.log_file_path).open("a", encoding="utf-8") as file:
            file.write(
                f"Firing {self.step_counter}: "
                f"{transition_name} ({transition_id})\n"
            )
            file.write(f"Current time: {self.simulation_time:.6f}\n")
            file.write(self.format_marking_vector(self.step_counter))
            file.write("\n\n")

    # ------------------------------------------------------------
    # Random seed
    # ------------------------------------------------------------

    def set_seed(self, seed: int):
        self.seed = seed
        self.rng = random.Random(self.seed)

    # ------------------------------------------------------------
    # Reset
    # ------------------------------------------------------------

    def reset(self):
        """
        Resets the marking, counters and random generator.

        This allows the same simulation trace to be reproduced
        when the same seed and the same initial marking are used.
        """
        self.net.reset_marking()
        self.rng = random.Random(self.seed)

        self.step_counter = 0
        self.simulation_time = 0.0

        self.last_fired_transition = None
        self.pending_transition = None

        self.arrived_tokens_by_place = {}

        self.initialize_transition_firing_counts()

        self.initialize_log_file()

    # ------------------------------------------------------------
    # Breakpoint configuration
    # ------------------------------------------------------------

    def set_breakpoint_firings(self, max_firings: int):
        if max_firings < 1:
            raise ValueError("The number of firings must be greater than or equal to 1.")

        self.breakpoint = BreakpointConfig(
            mode=BREAKPOINT_FIRINGS,
            max_firings=max_firings,
        )

    def set_breakpoint_simulation_time(self, final_time: float):
        if final_time <= 0:
            raise ValueError("The final simulation time must be greater than 0.")

        self.breakpoint = BreakpointConfig(
            mode=BREAKPOINT_SIMULATION_TIME,
            final_time=final_time,
        )

    def set_breakpoint_tokens_in_place(self, place_id: str, target_arrived_tokens: int):
        if place_id not in self.net.places:
            raise ValueError(f"Unknown place: {place_id}")

        if target_arrived_tokens < 1:
            raise ValueError("The number of arrived tokens must be greater than or equal to 1.")

        self.breakpoint = BreakpointConfig(
            mode=BREAKPOINT_TOKENS_IN_PLACE,
            place_id=place_id,
            target_arrived_tokens=target_arrived_tokens,
        )

    def reset_breakpoint_to_default(self):
        """
        Default breakpoint:
        stop after 1000 transition firings.
        """
        self.breakpoint = BreakpointConfig(
            mode=BREAKPOINT_FIRINGS,
            max_firings=1000,
        )

    def validate_breakpoint_after_model_change(self):
        """
        If the breakpoint refers to a place that no longer exists,
        it is reset to the default firing-based breakpoint.
        """
        if self.breakpoint.mode == BREAKPOINT_TOKENS_IN_PLACE:
            if self.breakpoint.place_id not in self.net.places:
                self.reset_breakpoint_to_default()

    def breakpoint_reached(self) -> bool:
        """
        Returns True if the current stopping condition has been reached.
        """
        self.validate_breakpoint_after_model_change()

        if self.breakpoint.mode == BREAKPOINT_FIRINGS:
            return self.step_counter >= self.breakpoint.max_firings

        if self.breakpoint.mode == BREAKPOINT_SIMULATION_TIME:
            return self.simulation_time >= self.breakpoint.final_time

        if self.breakpoint.mode == BREAKPOINT_TOKENS_IN_PLACE:
            place_id = self.breakpoint.place_id

            if place_id is None:
                return False

            arrived = self.arrived_tokens_by_place.get(place_id, 0)
            return arrived >= self.breakpoint.target_arrived_tokens

        return False

    def breakpoint_description(self) -> str:
        if self.breakpoint.mode == BREAKPOINT_FIRINGS:
            return f"Breakpoint: {self.breakpoint.max_firings} transition firings"

        if self.breakpoint.mode == BREAKPOINT_SIMULATION_TIME:
            return f"Breakpoint: simulation time {self.breakpoint.final_time}"

        if self.breakpoint.mode == BREAKPOINT_TOKENS_IN_PLACE:
            return (
                f"Breakpoint: {self.breakpoint.target_arrived_tokens} tokens "
                f"arrived in place {self.breakpoint.place_id}"
            )

        return "Breakpoint: unknown"

    # ------------------------------------------------------------
    # Enabled transitions
    # ------------------------------------------------------------

    def enabled_transitions(self):
        return self.net.enabled_transitions()

    def apply_conflict_resolution_sets(self, enabled_transitions: list[str]) -> list[str]:
        """
        Applies the user-defined conflict-resolution sets.

        Algorithm:
        1. Start with the enabled transition set.
        2. Go one by one through the user-defined conflict-resolution sets.
        3. If all transitions of a conflict set are enabled, select one of them
           according to probabilities or priorities.
        4. Remove the other transitions of that conflict set from the enabled set.
        5. After all conflict sets are processed, the final transition is selected
           uniformly from the remaining enabled transitions.
        """
        remaining = set(enabled_transitions)

        for conflict_id in sorted(self.net.conflict_resolution_sets.keys()):
            conflict_set = self.net.conflict_resolution_sets[conflict_id]
            conflict_transitions = set(conflict_set.transition_ids)

            if not conflict_transitions:
                continue

            # The rule is applied only if all transitions of the set are enabled.
            if not conflict_transitions.issubset(remaining):
                continue

            selected = self.select_from_conflict_set(conflict_set)

            remaining.difference_update(conflict_transitions)
            remaining.add(selected)

        return sorted(remaining)

    def select_from_conflict_set(self, conflict_set):
        """
        Selects one transition from a user-defined conflict set.
        """
        transition_ids = list(conflict_set.transition_ids)

        if conflict_set.resolution_type == "probability":
            weights = [
                float(conflict_set.probabilities.get(transition_id, 0.0))
                for transition_id in transition_ids
            ]

            total = sum(weights)

            if total <= 0:
                return self.rng.choice(sorted(transition_ids))

            return self.rng.choices(
                transition_ids,
                weights=weights,
                k=1,
            )[0]

        if conflict_set.resolution_type == "priority":
            priority_by_transition = {
                transition_id: int(conflict_set.priorities.get(transition_id, 0))
                for transition_id in transition_ids
            }

            best_priority = min(priority_by_transition.values())

            candidates = [
                transition_id
                for transition_id, priority in priority_by_transition.items()
                if priority == best_priority
            ]

            return self.rng.choice(sorted(candidates))

        return self.rng.choice(sorted(transition_ids))

    def select_transition_to_fire(self):
        """
        Selects one enabled transition.

        By default, if no user-defined conflict-resolution set applies,
        all enabled transitions have the same firing probability.
        """
        enabled = sorted(self.net.enabled_transitions())

        if not enabled:
            return None

        resolved_enabled = self.apply_conflict_resolution_sets(enabled)

        if not resolved_enabled:
            return None

        return self.rng.choice(sorted(resolved_enabled))

    # ------------------------------------------------------------
    # Time advance
    # ------------------------------------------------------------

    def time_increment_for_transition(self, transition_id: str) -> float:
        """
        Returns the simulation-time increment associated with one firing.

        Current implementation:
        - Untimed PN: time does not advance, always 0.
        - T-timed PN:
            deterministic: mean_time
            exponential: exponential sample with mean mean_time
            untimed: 0
        - T-time PN:
            finite interval: uniform sample in [min_time, max_time]
            infinite maximum: min_time
        - P-timed PN:
            currently approximated as 1 time unit per firing.
        """
        if transition_id not in self.net.transitions:
            return 0.0

        transition = self.net.transitions[transition_id]

        if self.net.is_untimed():
            return 0.0

        if self.net.is_t_timed():
            if transition.time_distribution == "deterministic":
                return transition.mean_time

            if transition.time_distribution == "exponential":
                if transition.mean_time <= 0:
                    return 0.0

                return self.rng.expovariate(1.0 / transition.mean_time)

            return 0.0

        if self.net.is_t_time():
            min_time = transition.min_time
            max_time = transition.max_time

            if max_time is None:
                return min_time

            return self.rng.uniform(min_time, max_time)

        if self.net.is_p_timed():
            return 1.0

        return 0.0

    # ------------------------------------------------------------
    # Firing
    # ------------------------------------------------------------

    def begin_step(self):
        """
        Begins one transition firing.

        Tokens from regular input places are removed immediately.
        Output tokens are not produced until complete_step() is called.
        """
        if self.pending_transition is not None:
            return None

        if self.breakpoint_reached():
            return None

        transition_id = self.select_transition_to_fire()

        if transition_id is None:
            self.last_fired_transition = None
            return None

        if self.net.begin_fire_transition(transition_id):
            self.pending_transition = transition_id
            self.last_fired_transition = transition_id
            return transition_id

        self.last_fired_transition = None
        return None

    def complete_step(self):
        """
        Completes the pending firing by adding tokens to output places.
        """
        if self.pending_transition is None:
            return None

        transition_id = self.pending_transition

        produced_tokens = self.net.complete_fire_transition(transition_id)

        for place_id, amount in produced_tokens.items():
            self.arrived_tokens_by_place[place_id] = (
                    self.arrived_tokens_by_place.get(place_id, 0) + amount
            )

        self.simulation_time += self.time_increment_for_transition(transition_id)

        self.pending_transition = None
        self.step_counter += 1
        self.last_fired_transition = transition_id
        self.increment_transition_firing_count(transition_id)

        self.write_log_firing(transition_id)

        return transition_id

    def step(self):
        """
        Non-graphical immediate simulation step.
        """
        transition_id = self.begin_step()

        if transition_id is None:
            return None

        self.complete_step()
        return transition_id

    def marking(self):
        return self.net.current_marking()

    @classmethod
    def from_json(cls, filename: str, seed: int = 100):
        net = PetriNet.from_json(filename)
        return cls(net, seed=seed)