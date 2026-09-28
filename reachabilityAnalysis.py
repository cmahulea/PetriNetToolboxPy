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
    transition_labels: dict[str, str] = field(default_factory=dict)

    markings: dict[str, tuple[int, ...]] = field(default_factory=dict)
    marking_to_label: dict[tuple[int, ...], str] = field(default_factory=dict)

    edges: list[tuple[str, str, str]] = field(default_factory=list)
    # Transition identifiers parallel to ``edges``.  The visible edge label can
    # be a user-defined transition name and is therefore not necessarily unique.
    # Keeping the identifier separately makes structural/property analysis robust.
    edge_transition_ids: list[str] = field(default_factory=list)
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
            transition_labels={
                transition_id: self.transition_label(transition_id)
                for transition_id in self.transition_ids
            },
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
                result.edge_transition_ids.append(transition_id)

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
# Strongly connected components and qualitative properties
# ------------------------------------------------------------

@dataclass
class ReachabilityPropertiesResult:
    """Qualitative properties derived from a complete reachability graph."""

    components: list[list[str]] = field(default_factory=list)
    transition_ids_by_component: list[set[str]] = field(default_factory=list)
    missing_transition_ids_by_component: list[set[str]] = field(default_factory=list)
    is_live: bool = False
    is_reversible: bool = False


def strongly_connected_components(result: ReachabilityResult) -> list[list[str]]:
    """
    Return the strongly connected components (SCCs) of the reachability graph.

    Tarjan's algorithm is used so no additional Python dependency is required.
    Components and marking labels are sorted deterministically for display.
    """
    nodes = set(result.markings.keys())
    adjacency = {node: [] for node in nodes}

    for source_label, target_label, _ in result.edges:
        nodes.add(source_label)
        nodes.add(target_label)
        adjacency.setdefault(source_label, []).append(target_label)
        adjacency.setdefault(target_label, [])

    index = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []

    def strongconnect(node: str):
        nonlocal index

        indices[node] = index
        lowlink[node] = index
        index += 1

        stack.append(node)
        on_stack.add(node)

        for successor in adjacency.get(node, []):
            if successor not in indices:
                strongconnect(successor)
                lowlink[node] = min(lowlink[node], lowlink[successor])
            elif successor in on_stack:
                lowlink[node] = min(lowlink[node], indices[successor])

        if lowlink[node] == indices[node]:
            component = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == node:
                    break

            component.sort(key=marking_label_key)
            components.append(component)

    for node in sorted(nodes, key=marking_label_key):
        if node not in indices:
            strongconnect(node)

    components.sort(
        key=lambda component: marking_label_key(component[0]) if component else 0
    )
    return components


def analyze_liveness_and_reversibility(
    result: ReachabilityResult,
) -> ReachabilityPropertiesResult:
    """
    Analyze liveness and reversibility using the user-specified SCC criteria.

    Liveness criterion:
        The PN is live iff, in every SCC of the reachability graph, every
        transition can fire.  A transition is considered able to fire in an
        SCC when at least one RG edge labelled by that transition leaves a
        marking belonging to that SCC.  Because every marking of an SCC can
        reach every other marking of the same SCC, this captures the stated
        criterion directly.

    Reversibility criterion:
        The PN is reversible iff the complete reachability graph has exactly
        one SCC.

    These conclusions require a complete finite reachability graph.
    """
    if result.unbounded:
        raise ValueError(
            "Liveness and reversibility cannot be concluded from the finite RG "
            "because unboundedness was detected."
        )

    if result.stopped_by_user or not result.completed:
        raise ValueError(
            "Liveness and reversibility require a complete reachability graph."
        )

    components = strongly_connected_components(result)
    all_transition_ids = set(result.transition_ids)

    transition_ids_by_component: list[set[str]] = []
    missing_transition_ids_by_component: list[set[str]] = []

    # New RGs keep an exact transition id parallel to every edge.  This avoids
    # ambiguity if two transitions happen to have the same visible label.
    if len(result.edge_transition_ids) != len(result.edges):
        raise ValueError(
            "The reachability graph does not contain transition identifiers "
            "required for SCC property analysis. Please regenerate the RG."
        )

    for component in components:
        component_nodes = set(component)
        fireable = {
            transition_id
            for (source_label, _target_label, _visible_label), transition_id
            in zip(result.edges, result.edge_transition_ids)
            if source_label in component_nodes
        }

        transition_ids_by_component.append(fireable)
        missing_transition_ids_by_component.append(
            all_transition_ids.difference(fireable)
        )

    is_live = all(
        not missing
        for missing in missing_transition_ids_by_component
    )
    is_reversible = len(components) == 1

    return ReachabilityPropertiesResult(
        components=components,
        transition_ids_by_component=transition_ids_by_component,
        missing_transition_ids_by_component=missing_transition_ids_by_component,
        is_live=is_live,
        is_reversible=is_reversible,
    )


def reachability_properties_text(
    result: ReachabilityResult,
    properties: ReachabilityPropertiesResult,
    net_name: str = "",
) -> str:
    """Build a readable report of SCCs, liveness and reversibility."""
    lines = []
    lines.append("Reachability graph qualitative properties")
    lines.append("========================================")
    lines.append("")

    if net_name:
        lines.append(f"Petri net model: {net_name}")

    lines.append(f"Reachable markings: {len(result.markings)}")
    lines.append(f"Strongly connected components: {len(properties.components)}")
    lines.append(f"Live: {'YES' if properties.is_live else 'NO'}")
    lines.append(f"Reversible: {'YES' if properties.is_reversible else 'NO'}")
    lines.append("")

    lines.append("Criteria used:")
    lines.append(
        "- Live iff every transition can fire in every strongly connected component."
    )
    lines.append(
        "- Reversible iff the reachability graph consists of one strongly connected component."
    )
    lines.append("")

    for index, component in enumerate(properties.components, start=1):
        fireable = sorted(properties.transition_ids_by_component[index - 1])
        missing = sorted(properties.missing_transition_ids_by_component[index - 1])

        def display_transition(transition_id: str) -> str:
            label = result.transition_labels.get(transition_id, transition_id)
            if label == transition_id:
                return transition_id
            return f"{label} ({transition_id})"

        lines.append(f"SCC {index}")
        lines.append("-" * (4 + len(str(index))))
        lines.append("Markings: " + ", ".join(component))
        lines.append(
            "Transitions that can fire: "
            + (
                ", ".join(display_transition(t) for t in fireable)
                if fireable else "none"
            )
        )
        lines.append(
            "Missing transitions: "
            + (
                ", ".join(display_transition(t) for t in missing)
                if missing else "none"
            )
        )
        lines.append("")

    return "\n".join(lines)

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



def save_scc_graph_pdf(
    result: ReachabilityResult,
    properties: ReachabilityPropertiesResult,
    pdf_path: str,
):
    """
    Draw the reachability graph grouping markings by strongly connected
    component. Each SCC is enclosed in a labelled Graphviz cluster.
    """
    try:
        from graphviz import Digraph
    except ImportError as error:
        raise RuntimeError(
            "The Python package 'graphviz' is not installed. "
            "Install it with: pip install graphviz"
        ) from error

    dot = Digraph("ReachabilityGraphSCC", format="pdf")
    dot.attr(rankdir="LR")
    dot.attr(
        label=(
            f"Strongly connected components: {len(properties.components)}   |   "
            f"Live: {'YES' if properties.is_live else 'NO'}   |   "
            f"Reversible: {'YES' if properties.is_reversible else 'NO'}"
        ),
        labelloc="t",
        fontsize="14",
    )

    # Cluster colors are deliberately light/dark enough to remain readable in
    # print while making different SCCs visually distinguishable.
    cluster_colors = [
        "#4e79a7", "#f28e2b", "#59a14f", "#e15759",
        "#76b7b2", "#edc948", "#b07aa1", "#ff9da7",
        "#9c755f", "#bab0ab",
    ]

    for index, component in enumerate(properties.components, start=1):
        color = cluster_colors[(index - 1) % len(cluster_colors)]
        missing = sorted(properties.missing_transition_ids_by_component[index - 1])
        missing_display = []
        for transition_id in missing:
            label = result.transition_labels.get(transition_id, transition_id)
            missing_display.append(
                transition_id if label == transition_id else f"{label} ({transition_id})"
            )

        with dot.subgraph(name=f"cluster_scc_{index}") as subgraph:
            subgraph.attr(
                label=(
                    f"SCC {index}"
                    if not missing_display
                    else f"SCC {index}  |  missing: {', '.join(missing_display)}"
                ),
                color=color,
                penwidth="2",
                style="rounded",
            )

            for label in component:
                if label in result.deadlock_nodes:
                    subgraph.node(
                        label,
                        label=label,
                        shape="circle",
                        style="filled",
                        fillcolor="#ffdddd",
                        color="red",
                        fontcolor="red",
                    )
                else:
                    subgraph.node(
                        label,
                        label=label,
                        shape="circle",
                        color=color,
                        penwidth="2",
                    )

    for source_label, target_label, transition_label in result.edges:
        dot.edge(source_label, target_label, label=transition_label)

    try:
        pdf_bytes = dot.pipe(format="pdf")
    except Exception as error:
        raise RuntimeError(
            "Graphviz could not generate the SCC PDF. "
            "Check that the Graphviz system executable is installed and available in PATH."
        ) from error

    Path(pdf_path).write_bytes(pdf_bytes)


def save_reachability_properties_txt(
    result: ReachabilityResult,
    properties: ReachabilityPropertiesResult,
    txt_path: str,
    net_name: str,
):
    """Save the SCC/liveness/reversibility report to a text file."""
    Path(txt_path).write_text(
        reachability_properties_text(result, properties, net_name),
        encoding="utf-8",
    )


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