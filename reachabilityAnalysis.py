# reachabilityAnalysis.py

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ReachabilityResult:
    completed: bool = False
    stopped_by_user: bool = False
    unbounded: bool = False

    unbounded_previous_label: str | None = None
    unbounded_new_label: str | None = None

    place_ids: list[str] = field(default_factory=list)
    transition_ids: list[str] = field(default_factory=list)

    markings: dict[str, tuple[int, ...]] = field(default_factory=dict)
    marking_to_label: dict[tuple[int, ...], str] = field(default_factory=dict)

    edges: list[tuple[str, str, str]] = field(default_factory=list)
    deadlock_nodes: set[str] = field(default_factory=set)

    explored_markings: int = 0
    message: str = ""


class ReachabilityAnalyzer:
    """
    Reachability graph computation for a Petri net.

    The algorithm explores markings starting from the initial marking.
    Enabled transitions are computed using:
    - regular arcs;
    - reading arcs;
    - inhibitor arcs;
    - user-defined priority conflict-resolution sets.

    If a newly found marking covers an already discovered marking,
    the net is considered unbounded and the computation stops.
    """

    def __init__(self, net):
        self.net = net

        self.place_ids = sorted(self.net.places.keys())
        self.transition_ids = sorted(self.net.transitions.keys())

        self.place_index = {
            place_id: index
            for index, place_id in enumerate(self.place_ids)
        }

        self.net.rebuild_transition_structures()

    # ------------------------------------------------------------
    # Main algorithm
    # ------------------------------------------------------------

    def compute(
        self,
        max_markings_before_question=10000,
        ask_continue_callback=None,
    ) -> ReachabilityResult:
        result = ReachabilityResult(
            place_ids=self.place_ids,
            transition_ids=self.transition_ids,
        )

        initial_marking = tuple(
            self.net.places[place_id].initial_tokens
            for place_id in self.place_ids
        )

        result.markings["m0"] = initial_marking
        result.marking_to_label[initial_marking] = "m0"

        queue = deque()
        queue.append(initial_marking)

        next_label_index = 1
        next_question_limit = max_markings_before_question

        while queue:
            current_marking = queue.popleft()
            current_label = result.marking_to_label[current_marking]

            enabled_transitions = self.enabled_transitions_at_marking(current_marking)

            if not enabled_transitions:
                result.deadlock_nodes.add(current_label)

            for transition_id in enabled_transitions:
                successor = self.successor_marking(current_marking, transition_id)

                if successor not in result.marking_to_label:
                    previous_covering_label = self.find_covered_previous_marking(
                        successor,
                        result.marking_to_label,
                    )

                    if previous_covering_label is not None:
                        new_label = f"m{next_label_index}"

                        result.unbounded = True
                        result.completed = False
                        result.unbounded_previous_label = previous_covering_label
                        result.unbounded_new_label = new_label
                        result.message = (
                            "The Petri net is not bounded. "
                            "A newly generated marking covers a previously discovered marking."
                        )

                        return result

                    new_label = f"m{next_label_index}"
                    next_label_index += 1

                    result.markings[new_label] = successor
                    result.marking_to_label[successor] = new_label
                    queue.append(successor)

                    if (
                        len(result.marking_to_label) >= next_question_limit
                        and queue
                        and ask_continue_callback is not None
                    ):
                        should_continue = ask_continue_callback(
                            len(result.marking_to_label)
                        )

                        if not should_continue:
                            result.stopped_by_user = True
                            result.completed = False
                            result.message = (
                                "Reachability graph generation was stopped by the user. "
                                "The generated graph is partial."
                            )
                            return result

                        next_question_limit += max_markings_before_question

                target_label = result.marking_to_label[successor]
                transition_label = self.transition_label(transition_id)

                result.edges.append(
                    (current_label, target_label, transition_label)
                )

            result.explored_markings += 1

        result.completed = True
        result.message = "Reachability graph generated successfully."
        return result

    # ------------------------------------------------------------
    # Enabled transitions
    # ------------------------------------------------------------

    def enabled_transitions_at_marking(self, marking: tuple[int, ...]) -> list[str]:
        enabled = []

        for transition_id in self.transition_ids:
            if self.is_transition_enabled_at_marking(transition_id, marking):
                enabled.append(transition_id)

        enabled = self.apply_priority_conflict_resolution(enabled)

        return enabled

    def is_transition_enabled_at_marking(
        self,
        transition_id: str,
        marking: tuple[int, ...],
    ) -> bool:
        structure = self.net.transition_structure(transition_id)

        # Regular input arcs: tokens must be available.
        for place_id, weight in structure.regular_inputs.items():
            if marking[self.place_index[place_id]] < weight:
                return False

        # Reading arcs: tokens are tested but not consumed.
        for place_id, weight in structure.reading_inputs.items():
            if marking[self.place_index[place_id]] < weight:
                return False

        # Inhibitor arcs: enabled only if tokens < weight.
        for place_id, weight in structure.inhibitor_inputs.items():
            if marking[self.place_index[place_id]] >= weight:
                return False

        return True

    def apply_priority_conflict_resolution(self, enabled_transitions: list[str]) -> list[str]:
        """
        Applies user-defined conflict-resolution rules to the transitions that
        are enabled at the marking being explored.

        For a priority rule it is NOT necessary for the complete user-defined
        set to be enabled.  The rule is applied to the enabled subset of that
        set.  Only transitions with the highest priority (smallest numeric
        value; priority 0 is highest) remain enabled.  If several transitions
        have the same highest priority, all of them remain possible successors
        in the reachability graph.

        Probability rules do not choose a single transition in reachability
        analysis because every positive-probability firing is reachable.  Their
        previous semantics are preserved: when the complete configured set is
        enabled, transitions with probability 0 are removed.
        """
        enabled = set(enabled_transitions)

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
                active = configured.intersection(enabled)

                if len(active) <= 1:
                    continue

                best_priority = min(
                    int(conflict_set.priorities.get(transition_id, 0))
                    for transition_id in active
                )

                lower_priority = {
                    transition_id
                    for transition_id in active
                    if int(conflict_set.priorities.get(transition_id, 0))
                    > best_priority
                }

                enabled.difference_update(lower_priority)

            elif conflict_set.resolution_type == "probability":
                # In a reachability graph, all positive-probability outcomes
                # remain possible.  Keep the established rule that probability
                # resolution applies when the complete configured set is enabled.
                if not configured.issubset(enabled):
                    continue

                for transition_id in configured:
                    probability = float(
                        conflict_set.probabilities.get(transition_id, 0.0)
                    )

                    if probability <= 0.0:
                        enabled.discard(transition_id)

        return sorted(enabled)

    # ------------------------------------------------------------
    # Successor marking
    # ------------------------------------------------------------

    def successor_marking(
        self,
        marking: tuple[int, ...],
        transition_id: str,
    ) -> tuple[int, ...]:
        structure = self.net.transition_structure(transition_id)

        successor = list(marking)

        for place_id, weight in structure.regular_inputs.items():
            successor[self.place_index[place_id]] -= weight

        for place_id, weight in structure.regular_outputs.items():
            successor[self.place_index[place_id]] += weight

        return tuple(successor)

    # ------------------------------------------------------------
    # Boundedness test
    # ------------------------------------------------------------

    def find_covered_previous_marking(
        self,
        new_marking: tuple[int, ...],
        previous_markings: dict[tuple[int, ...], str],
    ) -> str | None:
        """
        Returns the label of a previously discovered marking m such that:

            new_marking >= m

        and at least one component is strictly greater.

        Following the user specification, the comparison is made against
        all already discovered markings.
        """
        for previous_marking, label in previous_markings.items():
            if self.covers_strictly(new_marking, previous_marking):
                return label

        return None

    @staticmethod
    def covers_strictly(
        new_marking: tuple[int, ...],
        old_marking: tuple[int, ...],
    ) -> bool:
        greater_or_equal = all(
            new_value >= old_value
            for new_value, old_value in zip(new_marking, old_marking)
        )

        strictly_greater = any(
            new_value > old_value
            for new_value, old_value in zip(new_marking, old_marking)
        )

        return greater_or_equal and strictly_greater

    # ------------------------------------------------------------
    # Labels
    # ------------------------------------------------------------

    def transition_label(self, transition_id: str) -> str:
        transition = self.net.transitions[transition_id]

        if transition.name:
            return transition.name

        return transition_id


# ------------------------------------------------------------
# Output files
# ------------------------------------------------------------

def save_reachability_graph_pdf(result: ReachabilityResult, pdf_path: str):
    """
    Saves the reachability graph as a PDF file using Graphviz.
    """
    try:
        from graphviz import Digraph
    except ImportError as error:
        raise RuntimeError(
            "The Python package 'graphviz' is not installed. "
            "Install it with: pip install graphviz"
        ) from error

    dot = Digraph("ReachabilityGraph", format="pdf")
    dot.attr(rankdir="LR")

    for label in sorted(result.markings.keys(), key=marking_label_key):
        if label in result.deadlock_nodes:
            dot.node(
                label,
                label=label,
                shape="circle",
                style="filled",
                fillcolor="#ffdddd",
                color="red",
                fontcolor="red",
            )
        else:
            dot.node(
                label,
                label=label,
                shape="circle",
            )

    for source_label, target_label, transition_label in result.edges:
        dot.edge(
            source_label,
            target_label,
            label=transition_label,
        )

    try:
        pdf_bytes = dot.pipe(format="pdf")
    except Exception as error:
        raise RuntimeError(
            "Graphviz could not generate the PDF. "
            "Check that the Graphviz system executable is installed and available in PATH."
        ) from error

    Path(pdf_path).write_bytes(pdf_bytes)


def save_marking_list_txt(result: ReachabilityResult, txt_path: str, net_name: str):
    """
    Saves the list of markings and arcs in a text file.
    """
    with open(txt_path, "w", encoding="utf-8") as file:
        file.write("Reachability graph markings\n")
        file.write("===========================\n\n")

        file.write(f"Petri net model: {net_name}\n")
        file.write(f"Number of places: {len(result.place_ids)}\n")
        file.write(f"Number of transitions: {len(result.transition_ids)}\n")
        file.write(f"Number of generated markings: {len(result.markings)}\n")
        file.write(f"Number of generated arcs: {len(result.edges)}\n\n")

        file.write("Place order used in marking vectors:\n")

        for index, place_id in enumerate(result.place_ids, start=1):
            file.write(f"{index}: {place_id}\n")

        file.write("\nMarkings:\n")

        for label in sorted(result.markings.keys(), key=marking_label_key):
            marking = result.markings[label]
            vector = " ".join(str(value) for value in marking)

            deadlock_text = "  DEADLOCK" if label in result.deadlock_nodes else ""
            file.write(f"{label} = [{vector}]{deadlock_text}\n")

        file.write("\nArcs:\n")

        for source_label, target_label, transition_label in result.edges:
            file.write(f"{source_label} --{transition_label}--> {target_label}\n")

        if result.stopped_by_user:
            file.write("\nWARNING:\n")
            file.write("The computation was stopped by the user. The graph is partial.\n")

        if result.unbounded:
            file.write("\nUNBOUNDEDNESS DETECTED:\n")
            file.write(
                f"A newly generated marking {result.unbounded_new_label} "
                f"covers the previous marking {result.unbounded_previous_label}.\n"
            )


def marking_label_key(label: str) -> int:
    if label.startswith("m"):
        try:
            return int(label[1:])
        except ValueError:
            return 0

    return 0