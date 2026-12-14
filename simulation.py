# simulation.py

from dataclasses import dataclass
from pathlib import Path
from datetime import datetime
import random
import math

from petriNet import PetriNet, sorted_ids


BREAKPOINT_FIRINGS = "firings"
BREAKPOINT_SIMULATION_TIME = "simulation_time"
BREAKPOINT_TOKENS_IN_PLACE = "tokens_in_place"

_TIME_EPSILON = 1e-9


@dataclass
class BreakpointConfig:
    """Configuration of the simulation stopping condition."""

    mode: str = BREAKPOINT_FIRINGS
    max_firings: int = 1000
    final_time: float = 1000.0
    place_id: str | None = None
    target_arrived_tokens: int = 1


class PetriNetSimulation:
    """
    Simulation engine independent of the graphical interface.

    Supported semantics
    -------------------
    Untimed PN
        Standard interleaving semantics. Simulation time remains 0.

    T-timed PN
        A firing delay is sampled when a transition becomes effectively enabled.
        The sampled firing date is kept while the transition remains continuously
        enabled. The transition with the earliest firing date wins the race.
        ``untimed`` transitions have zero delay and therefore behave as immediate
        transitions.

    T-time PN
        A firing date is sampled when a transition becomes effectively enabled.
        For a finite interval [min_time, max_time], the simulator samples uniformly
        inside that interval. If max_time is infinity, the earliest firing time
        ``min_time`` is used. The sampled firing date is kept while the transition
        remains continuously enabled.

    P-timed PN
        Time is attached to tokens in places. A token produced in a place becomes
        available after the place holding time. Initial-marking tokens are available
        at time 0. If no transition can fire at the current time, the simulation
        clock jumps to the next token-availability event.

    Conflict-resolution rules are applied before selecting/firing transitions.
    Priority rules act on the currently enabled subset. Probability rules retain
    their existing semantics.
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

        # Timed-state information. These structures are simulation state only;
        # they are deliberately not stored in the Petri-net model or PNML file.
        self.transition_due_times: dict[str, float] = {}
        self.place_token_ready_times: dict[str, list[float]] = {}
        self._enabled_after_input_removal: set[str] = set()

        self._initialize_timed_state()

    # ------------------------------------------------------------
    # Transition firing counters
    # ------------------------------------------------------------

    def initialize_transition_firing_counts(self):
        self.transition_firing_counts = {
            transition_id: 0
            for transition_id in self.net.transitions
        }

    def increment_transition_firing_count(self, transition_id: str):
        if transition_id not in self.transition_firing_counts:
            self.transition_firing_counts[transition_id] = 0
        self.transition_firing_counts[transition_id] += 1

    def transition_firing_count_rows(self):
        """Return firing statistics for every transition.

        For timed Petri nets (T-timed, T-time and P-timed), two additional
        performance measures are included:

        - throughput = number of firings / total simulation time;
        - mean_time_between_firings = 1 / throughput = total time / firings.

        If the total simulation time is zero, both measures are undefined and
        ``None`` is returned.  If time is positive but a transition has never
        fired, its throughput is 0 and its mean inter-firing time is infinity.
        """
        rows = []
        timed_net = self.net.is_timed()
        total_time = float(self.simulation_time)

        for transition_id in sorted_ids(self.net.transitions.keys()):
            transition = self.net.transitions[transition_id]
            firings = self.transition_firing_counts.get(transition_id, 0)

            row = {
                "transition_id": transition_id,
                "label": transition.name,
                "firings": firings,
            }

            if timed_net:
                if total_time <= _TIME_EPSILON:
                    throughput = None
                    mean_time_between_firings = None
                elif firings <= 0:
                    throughput = 0.0
                    mean_time_between_firings = float("inf")
                else:
                    throughput = firings / total_time
                    mean_time_between_firings = 1.0 / throughput

                row["throughput"] = throughput
                row["mean_time_between_firings"] = mean_time_between_firings

            rows.append(row)

        return rows

    # ------------------------------------------------------------
    # Log file
    # ------------------------------------------------------------

    def ordered_place_ids(self) -> list[str]:
        return sorted_ids(self.net.places.keys())

    def ordered_transition_ids(self) -> list[str]:
        return sorted_ids(self.net.transitions.keys())

    def format_place_order(self) -> str:
        parts = []
        for index, place_id in enumerate(self.ordered_place_ids(), start=1):
            place = self.net.places[place_id]
            parts.append(f"{index}:{place.name}({place_id})")
        return ", ".join(parts)

    def format_marking_vector(self, index: int) -> str:
        values = [
            str(self.net.places[place_id].tokens)
            for place_id in self.ordered_place_ids()
        ]
        return f"m_{index} = [" + " ".join(values) + "]"

    def configure_log_file(
        self,
        enabled: bool,
        log_file_path: str | None = None,
        model_name: str = "newPN.xml",
    ):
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
            file.write(f"Timed model: {'yes' if self.net.is_timed() else 'no'}\n")
            file.write(f"Number of places: {len(self.net.places)}\n")
            file.write(f"Number of transitions: {len(self.net.transitions)}\n")
            file.write(f"Number of arcs: {len(self.net.arcs)}\n")
            file.write(f"Seed: {self.seed}\n")
            file.write(f"{self.breakpoint_description()}\n\n")

            if self.net.is_p_timed():
                file.write("P-timed semantics: initial tokens are available at time 0.\n\n")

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
        parts = []
        for place_id in sorted_ids(self.net.places):
            place = self.net.places[place_id]
            parts.append(f"{place.name}({place_id})={place.tokens}")
        return ", ".join(parts)

    def write_log_firing(self, transition_id: str):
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
    # Random seed and reset
    # ------------------------------------------------------------

    def set_seed(self, seed: int):
        self.seed = seed
        self.rng = random.Random(self.seed)

    def reset(self):
        """Reset marking, time, random generator and all timed state."""
        self.net.reset_marking()
        self.rng = random.Random(self.seed)

        self.step_counter = 0
        self.simulation_time = 0.0
        self.last_fired_transition = None
        self.pending_transition = None
        self.arrived_tokens_by_place = {}

        self.initialize_transition_firing_counts()
        self._initialize_timed_state()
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
        if not self.net.is_timed():
            raise ValueError("Simulation-time breakpoint requires a timed PN.")
        if not math.isfinite(final_time) or final_time <= 0:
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
        self.breakpoint = BreakpointConfig(
            mode=BREAKPOINT_FIRINGS,
            max_firings=1000,
        )

    def validate_breakpoint_after_model_change(self):
        if self.breakpoint.mode == BREAKPOINT_TOKENS_IN_PLACE:
            if self.breakpoint.place_id not in self.net.places:
                self.reset_breakpoint_to_default()

    def breakpoint_reached(self) -> bool:
        self.validate_breakpoint_after_model_change()

        if self.breakpoint.mode == BREAKPOINT_FIRINGS:
            return self.step_counter >= self.breakpoint.max_firings

        if self.breakpoint.mode == BREAKPOINT_SIMULATION_TIME:
            return self.simulation_time >= self.breakpoint.final_time - _TIME_EPSILON

        if self.breakpoint.mode == BREAKPOINT_TOKENS_IN_PLACE:
            place_id = self.breakpoint.place_id
            if place_id is None:
                return False
            return (
                self.arrived_tokens_by_place.get(place_id, 0)
                >= self.breakpoint.target_arrived_tokens
            )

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

    def _advance_time(self, new_time: float) -> bool:
        """
        Advance the simulation clock, respecting a simulation-time breakpoint.

        Returns True if ``new_time`` was reached. If the breakpoint occurs first,
        the clock is moved exactly to the breakpoint and False is returned.
        """
        new_time = max(float(new_time), self.simulation_time)

        if self.breakpoint.mode == BREAKPOINT_SIMULATION_TIME:
            final_time = self.breakpoint.final_time
            if new_time > final_time + _TIME_EPSILON:
                self.simulation_time = final_time
                return False

        self.simulation_time = new_time
        return True

    # ------------------------------------------------------------
    # Conflict resolution
    # ------------------------------------------------------------

    def enabled_transitions(self):
        """Return transitions enabled at the current simulation time."""
        if self.net.is_p_timed():
            return self._p_timed_enabled_transitions(self.simulation_time)
        return self.net.enabled_transitions()

    def apply_conflict_resolution_sets(self, enabled_transitions: list[str]) -> list[str]:
        """
        Apply user-defined conflict-resolution sets in stored order.

        Priority sets are applied to the currently enabled subset: only the
        transitions with the smallest numerical priority remain. Probability
        sets retain the existing semantics and are applied when the complete
        configured set is enabled.
        """
        remaining = set(enabled_transitions)

        for conflict_id in sorted(self.net.conflict_resolution_sets.keys()):
            conflict_set = self.net.conflict_resolution_sets[conflict_id]
            configured = {
                transition_id
                for transition_id in conflict_set.transition_ids
                if transition_id in self.net.transitions
            }

            if not configured:
                continue

            if conflict_set.resolution_type == "priority":
                active = configured.intersection(remaining)
                if len(active) <= 1:
                    continue

                best_priority = min(
                    int(conflict_set.priorities.get(transition_id, 0))
                    for transition_id in active
                )
                highest_priority = {
                    transition_id
                    for transition_id in active
                    if int(conflict_set.priorities.get(transition_id, 0)) == best_priority
                }
                remaining.difference_update(active - highest_priority)

            elif conflict_set.resolution_type == "probability":
                if not configured.issubset(remaining):
                    continue

                selected = self.select_from_conflict_set(
                    conflict_set,
                    candidate_transition_ids=sorted(configured),
                )
                remaining.difference_update(configured)
                if selected is not None:
                    remaining.add(selected)

        return sorted(remaining)

    def select_from_conflict_set(self, conflict_set, candidate_transition_ids=None):
        if candidate_transition_ids is None:
            transition_ids = list(conflict_set.transition_ids)
        else:
            transition_ids = list(candidate_transition_ids)

        if not transition_ids:
            return None

        if conflict_set.resolution_type == "probability":
            weights = [
                float(conflict_set.probabilities.get(transition_id, 0.0))
                for transition_id in transition_ids
            ]
            if sum(weights) <= 0:
                return self.rng.choice(sorted(transition_ids))
            return self.rng.choices(transition_ids, weights=weights, k=1)[0]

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

    # ------------------------------------------------------------
    # Timed state helpers
    # ------------------------------------------------------------

    def _initialize_timed_state(self):
        self.transition_due_times = {}
        self._enabled_after_input_removal = set()

        # One availability timestamp per token. Initial tokens have no known
        # previous residence time, therefore they are available at time 0.
        self.place_token_ready_times = {
            place_id: [0.0] * int(place.tokens)
            for place_id, place in self.net.places.items()
        } if self.net.is_p_timed() else {}

    def _sample_distribution(self, distribution: str, mean_time: float) -> float:
        mean_time = max(0.0, float(mean_time))

        if distribution == "deterministic":
            return mean_time

        if distribution == "exponential":
            if mean_time <= _TIME_EPSILON:
                return 0.0
            return self.rng.expovariate(1.0 / mean_time)

        # "untimed" and unknown values are immediate.
        return 0.0

    def _sample_transition_delay(self, transition_id: str) -> float:
        transition = self.net.transitions[transition_id]

        if self.net.is_t_timed():
            return self._sample_distribution(
                transition.time_distribution,
                transition.mean_time,
            )

        if self.net.is_t_time():
            minimum = max(0.0, float(transition.min_time))
            maximum = transition.max_time

            if maximum is None:
                # This preserves the simulator policy used in the previous
                # implementation: an unbounded interval fires at its earliest
                # admissible time.
                return minimum

            maximum = max(minimum, float(maximum))
            if maximum <= minimum + _TIME_EPSILON:
                return minimum
            return self.rng.uniform(minimum, maximum)

        return 0.0

    def _sync_transition_due_times(self, effective_enabled: list[str]):
        effective = set(effective_enabled)

        # A transition loses its clock if it ceases to be effectively enabled.
        for transition_id in list(self.transition_due_times):
            if transition_id not in effective:
                del self.transition_due_times[transition_id]

        # Newly enabled transitions receive a firing date once. That date is
        # retained while the transition remains continuously enabled.
        for transition_id in sorted(effective):
            if transition_id not in self.transition_due_times:
                delay = self._sample_transition_delay(transition_id)
                self.transition_due_times[transition_id] = (
                    self.simulation_time + max(0.0, delay)
                )

    def _select_transition_timed(self):
        enabled = sorted(self.net.enabled_transitions())
        if not enabled:
            self.transition_due_times.clear()
            return None

        effective = self.apply_conflict_resolution_sets(enabled)
        if not effective:
            self.transition_due_times.clear()
            return None

        self._sync_transition_due_times(effective)

        next_due = min(self.transition_due_times[t] for t in effective)
        if not self._advance_time(next_due):
            return None

        candidates = [
            transition_id
            for transition_id in effective
            if abs(self.transition_due_times[transition_id] - next_due) <= _TIME_EPSILON
        ]
        return self.rng.choice(sorted(candidates))

    # ------------------------------------------------------------
    # P-timed PN token availability
    # ------------------------------------------------------------

    def _ensure_place_token_state_consistent(self):
        """
        Keep token timestamp lists consistent with the logical marking.

        Normally the lists are modified together with the marking. This small
        safeguard also makes the simulation robust if an external caller changes
        token counts before a reset.
        """
        for place_id, place in self.net.places.items():
            times = self.place_token_ready_times.setdefault(place_id, [])
            difference = int(place.tokens) - len(times)
            if difference > 0:
                times.extend([self.simulation_time] * difference)
            elif difference < 0:
                del times[difference:]
            times.sort()

        for place_id in list(self.place_token_ready_times):
            if place_id not in self.net.places:
                del self.place_token_ready_times[place_id]

    def available_tokens_in_place(self, place_id: str, at_time: float | None = None) -> int:
        if place_id not in self.net.places:
            return 0
        self._ensure_place_token_state_consistent()
        if at_time is None:
            at_time = self.simulation_time
        return sum(
            1
            for ready_time in self.place_token_ready_times.get(place_id, [])
            if ready_time <= at_time + _TIME_EPSILON
        )

    def waiting_tokens_in_place(self, place_id: str, at_time: float | None = None) -> int:
        """Return the number of P-timed tokens not yet available."""
        if place_id not in self.net.places:
            return 0
        self._ensure_place_token_state_consistent()
        if at_time is None:
            at_time = self.simulation_time
        return sum(
            1
            for ready_time in self.place_token_ready_times.get(place_id, [])
            if ready_time > at_time + _TIME_EPSILON
        )

    def has_frozen_token_in_place(self, place_id: str, at_time: float | None = None) -> bool:
        """Return True if at least one token is still frozen in a P-timed place.

        A token is frozen at time ``t`` when its availability timestamp is strictly
        greater than ``t``.  This helper is used by the GUI to fill the place in
        white whenever at least one frozen token is present.
        """
        if place_id not in self.net.places:
            return False
        self._ensure_place_token_state_consistent()
        if at_time is None:
            at_time = self.simulation_time
        return any(
            ready_time > at_time + _TIME_EPSILON
            for ready_time in self.place_token_ready_times.get(place_id, [])
        )

    def _p_timed_is_enabled(self, transition_id: str, at_time: float) -> bool:
        if transition_id not in self.net.transitions:
            return False

        structure = self.net.transition_structure(transition_id)

        for place_id, weight in structure.regular_inputs.items():
            if self.available_tokens_in_place(place_id, at_time) < weight:
                return False

        for place_id, weight in structure.reading_inputs.items():
            if self.available_tokens_in_place(place_id, at_time) < weight:
                return False

        # Inhibitor arcs inspect the physical marking. A token that is still
        # completing its residence time is nevertheless present in the place.
        for place_id, weight in structure.inhibitor_inputs.items():
            if self.net.places[place_id].tokens >= weight:
                return False

        return True

    def _p_timed_enabled_transitions(self, at_time: float) -> list[str]:
        return [
            transition_id
            for transition_id in self.net.transitions
            if self._p_timed_is_enabled(transition_id, at_time)
        ]

    def _next_token_ready_time(self) -> float | None:
        self._ensure_place_token_state_consistent()
        future_times = [
            ready_time
            for times in self.place_token_ready_times.values()
            for ready_time in times
            if ready_time > self.simulation_time + _TIME_EPSILON
        ]
        return min(future_times) if future_times else None

    def _select_transition_p_timed(self):
        # Time advances only when no transition can fire with the tokens that
        # are currently available.
        while True:
            enabled = sorted(
                self._p_timed_enabled_transitions(self.simulation_time)
            )

            if enabled:
                effective = self.apply_conflict_resolution_sets(enabled)
                if not effective:
                    return None
                return self.rng.choice(sorted(effective))

            next_ready_time = self._next_token_ready_time()
            if next_ready_time is None:
                return None

            if not self._advance_time(next_ready_time):
                return None

    def _consume_p_timed_inputs(self, transition_id: str) -> bool:
        if not self._p_timed_is_enabled(transition_id, self.simulation_time):
            return False

        structure = self.net.transition_structure(transition_id)
        self._ensure_place_token_state_consistent()

        for place_id, weight in structure.regular_inputs.items():
            times = self.place_token_ready_times[place_id]
            times.sort()

            available_indices = [
                index
                for index, ready_time in enumerate(times)
                if ready_time <= self.simulation_time + _TIME_EPSILON
            ]

            if len(available_indices) < weight:
                return False

            # Delete from the end so indices stay valid. Oldest available tokens
            # are consumed first; tokens are otherwise indistinguishable.
            for index in reversed(available_indices[:weight]):
                del times[index]

            self.net.places[place_id].tokens -= weight

        return True

    def _add_p_timed_output_tokens(self, produced_tokens: dict[str, int]):
        for place_id, amount in produced_tokens.items():
            place = self.net.places[place_id]
            times = self.place_token_ready_times.setdefault(place_id, [])

            for _ in range(amount):
                delay = self._sample_distribution(
                    place.time_distribution,
                    place.mean_time,
                )
                times.append(self.simulation_time + max(0.0, delay))

            times.sort()

    # ------------------------------------------------------------
    # Transition selection
    # ------------------------------------------------------------

    def select_transition_to_fire(self):
        """Select the next transition according to the active PN semantics."""
        if self.net.is_p_timed():
            return self._select_transition_p_timed()

        if self.net.is_t_timed() or self.net.is_t_time():
            return self._select_transition_timed()

        enabled = sorted(self.net.enabled_transitions())
        if not enabled:
            return None

        resolved_enabled = self.apply_conflict_resolution_sets(enabled)
        if not resolved_enabled:
            return None

        return self.rng.choice(sorted(resolved_enabled))

    def time_increment_for_transition(self, transition_id: str) -> float:
        """
        Compatibility helper returning a newly sampled node delay.

        The simulation engine itself no longer adds this value after a firing.
        Timed transition clocks are scheduled when transitions become enabled,
        and P-timed clocks are carried by tokens in places.
        """
        if transition_id not in self.net.transitions:
            return 0.0

        if self.net.is_t_timed() or self.net.is_t_time():
            return self._sample_transition_delay(transition_id)

        return 0.0

    # ------------------------------------------------------------
    # Firing
    # ------------------------------------------------------------

    def begin_step(self):
        """
        Begin one firing.

        For transition-timed nets the simulation time has already advanced to
        the firing date when this method returns. For P-timed nets it has already
        advanced to the earliest token-availability event needed for the firing.
        """
        if self.net.is_interpreted():
            raise ValueError("Interpreted PN requires external inputs; use the ST controller.")
        if self.pending_transition is not None:
            return None

        if self.breakpoint_reached():
            return None

        transition_id = self.select_transition_to_fire()
        if transition_id is None:
            self.last_fired_transition = None
            return None

        if self.net.is_p_timed():
            fired = self._consume_p_timed_inputs(transition_id)
        else:
            fired = self.net.begin_fire_transition(transition_id)

        if not fired:
            self.last_fired_transition = None
            return None

        # Used to implement enabling-memory semantics for transition clocks.
        if self.net.is_t_timed() or self.net.is_t_time():
            self._enabled_after_input_removal = set(self.net.enabled_transitions())

        self.pending_transition = transition_id
        self.last_fired_transition = transition_id
        return transition_id

    def _update_transition_clocks_after_firing(self, fired_transition_id: str):
        """
        Preserve clocks only for transitions that stayed enabled throughout the
        firing. The fired transition itself always receives a new clock if it is
        enabled again in the resulting marking.
        """
        if not (self.net.is_t_timed() or self.net.is_t_time()):
            return

        post_enabled = set(self.net.enabled_transitions())
        continuously_enabled = (
            self._enabled_after_input_removal
            .intersection(post_enabled)
        )
        continuously_enabled.discard(fired_transition_id)

        self.transition_due_times = {
            transition_id: due_time
            for transition_id, due_time in self.transition_due_times.items()
            if transition_id in continuously_enabled
        }
        self._enabled_after_input_removal = set()

    def complete_step(self):
        """Complete the pending firing by producing its output tokens."""
        if self.pending_transition is None:
            return None

        transition_id = self.pending_transition
        produced_tokens = self.net.complete_fire_transition(transition_id)

        if self.net.is_p_timed():
            self._add_p_timed_output_tokens(produced_tokens)

        for place_id, amount in produced_tokens.items():
            self.arrived_tokens_by_place[place_id] = (
                self.arrived_tokens_by_place.get(place_id, 0) + amount
            )

        # Time is NOT added here. It was advanced by the event scheduler before
        # the transition started firing.
        self.pending_transition = None
        self.step_counter += 1
        self.last_fired_transition = transition_id
        self.increment_transition_firing_count(transition_id)

        self._update_transition_clocks_after_firing(transition_id)
        self.write_log_firing(transition_id)

        return transition_id

    def step(self):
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
