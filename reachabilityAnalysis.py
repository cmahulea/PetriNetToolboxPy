# reachabilityAnalysis.py

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from petriNet import sorted_ids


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
    # Copy of net.reduction_notes when the graph was computed (see reduction.py).
    reduction_notes: list = field(default_factory=list)


class ReachabilityAnalyzer:
    """
    Reachability graph computation for a Petri net.

    The algorithm explores markings starting from the initial marking.
    Enabled transitions are computed using:
    - regular arcs;
    - reading arcs;
    - inhibitor arcs;
    - user-defined priority conflict-resolution sets.

    For monotone nets, strict coverage of an ancestor along a firing path
    is a valid unboundedness witness. No such inference for nonmonotone nets.
    """

    def __init__(self, net):
        self.net = net

        self.place_ids = sorted_ids(self.net.places.keys())
        self.transition_ids = sorted_ids(self.net.transitions.keys())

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
        if not self.net.is_untimed():
            raise ValueError("Classical reachability requires an Untimed PN.")
        if max_markings_before_question < 1:
            raise ValueError("Exploration batch size must be positive.")
        result = ReachabilityResult(
            place_ids=self.place_ids,
            transition_ids=self.transition_ids,
            transition_labels={
                transition_id: self.transition_label(transition_id)
                for transition_id in self.transition_ids
            },
            reduction_notes=[dict(note) for note in getattr(self.net, "reduction_notes", [])],
        )

        initial_marking = tuple(
            self.net.places[place_id].initial_tokens
            for place_id in self.place_ids
        )

        result.markings["m0"] = initial_marking
        result.marking_to_label[initial_marking] = "m0"

        queue = deque()
        queue.append(initial_marking)
        parent = {initial_marking: None}
        monotone = not self.net.conflict_resolution_sets and not any(
            arc.arc_type == "inhibitor" for arc in self.net.arcs.values()
        )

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
                    previous_covering_label = None
                    if monotone:
                        ancestor = current_marking
                        while ancestor is not None:
                            if self.covers_strictly(successor, ancestor):
                                previous_covering_label = result.marking_to_label[ancestor]
                                break
                            ancestor = parent[ancestor]

                    if previous_covering_label is not None:
                        new_label = f"m{next_label_index}"

                        result.unbounded = True
                        result.completed = False
                        result.unbounded_previous_label = previous_covering_label
                        result.unbounded_new_label = new_label
                        result.message = (
                            "The Petri net is not bounded. "
                            "A newly generated marking strictly covers an ancestor on a firing path."
                        )

                        return result

                    new_label = f"m{next_label_index}"
                    next_label_index += 1

                    result.markings[new_label] = successor
                    result.marking_to_label[successor] = new_label
                    queue.append(successor)
                    parent[successor] = current_marking

                    if (
                        len(result.marking_to_label) >= next_question_limit
                        and queue
                    ):
                        should_continue = (ask_continue_callback(len(result.marking_to_label))
                                           if ask_continue_callback is not None else False)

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

        return sorted_ids(enabled)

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
    terminal_components: set[int] = field(default_factory=set)  # zero-based SCC indices
    is_live: bool = False
    is_reversible: bool = False


def strongly_connected_components(result: ReachabilityResult) -> list[list[str]]:
    """Iterative Kosaraju, O(V+E), no Python recursion-depth limit."""
    nodes = set(result.markings)
    adj = {n: [] for n in nodes}
    rev = {n: [] for n in nodes}
    for u,v,_ in result.edges:
        adj.setdefault(u, []).append(v)
        adj.setdefault(v, [])
        rev.setdefault(v, []).append(u)
        rev.setdefault(u, [])
    seen, order = set(), []
    for root in sorted(adj, key=marking_label_key):
        if root in seen: continue
        seen.add(root)
        stack = [(root, iter(adj[root]))]
        while stack:
            u, it = stack[-1]
            v = next(it, None)
            if v is None:
                stack.pop(); order.append(u)
            elif v not in seen:
                seen.add(v); stack.append((v,iter(adj[v])))
    seen, components = set(), []
    for root in reversed(order):
        if root in seen: continue
        seen.add(root); todo=[root]; component=[]
        while todo:
            u=todo.pop(); component.append(u)
            for v in rev[u]:
                if v not in seen:
                    seen.add(v); todo.append(v)
        components.append(sorted(component,key=marking_label_key))
    return sorted(components,key=lambda c:marking_label_key(c[0]))


def analyze_liveness_and_reversibility(
    result: ReachabilityResult,
) -> ReachabilityPropertiesResult:
    """A complete finite RG is live iff each terminal SCC contains every
    transition label; reversible iff it has exactly one SCC. A nonterminal SCC
    may reach another SCC where a missing transition can fire later.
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

    owner = {node:i for i,comp in enumerate(components) for node in comp}
    terminal = set(range(len(components)))
    transition_ids_by_component = [set() for _ in components]
    for (source,target,_), tid in zip(result.edges,result.edge_transition_ids):
        i,j = owner[source], owner[target]
        transition_ids_by_component[i].add(tid)
        if i != j:
            terminal.discard(i)
    missing_transition_ids_by_component = [all_transition_ids - ts for ts in transition_ids_by_component]
    is_live = all(not missing_transition_ids_by_component[i] for i in terminal)
    is_reversible = len(components) == 1

    return ReachabilityPropertiesResult(
        components=components,
        transition_ids_by_component=transition_ids_by_component,
        missing_transition_ids_by_component=missing_transition_ids_by_component,
        terminal_components=terminal,
        is_live=is_live,
        is_reversible=is_reversible,
    )


def transfer_report(
    result: ReachabilityResult,
    properties: ReachabilityPropertiesResult,
) -> tuple[list[str], dict]:
    """Which properties of the reduced net hold for the original net.

    Uses the reductions recorded in ``result.reduction_notes`` (reduction.py).
    Returns the report lines and a dict {"bounded", "live", "reversible"} whose
    values are True, False or None (cannot be concluded).

    Conditions checked (audit 2026-11; proofs in the audit report, verified on
    random nets):
    - RA1, q = removed place, p = fused place:
        * liveness: if p has no input transition, t fires at most M0(p) times,
          so the original net is NOT live;
        * reversibility, •q = {t}: the original is reversible iff the reduced
          net is reversible AND (an output transition of q fires in the reduced
          graph, so q can be emptied, OR p is never marked);
        * reversibility, •q != {t}: does not transfer (only "not reversible").
    - RA2: boundedness transfers if a P-semiflow covers the removed place;
      with pre-firing (M0(p) > 0) reversibility does not transfer.
    - RC2 generalized: liveness does not transfer (only "not live").
    RB1, RB2, RC1 and classical RC2 need no condition.
    """
    notes = result.reduction_notes
    verdict = {"bounded": not result.unbounded and result.completed,
               "live": properties.is_live, "reversible": properties.is_reversible}
    if not notes:
        return [], verdict
    fired = set(result.edge_transition_ids)
    lines = ["Transfer to the original net (reductions applied in this session):"]

    def unknown(prop):
        if verdict[prop] is True:
            verdict[prop] = None

    for note in notes:
        rule = note.get("rule")
        if rule == "RA1":
            p, q, t = note["place"], note["removed_place"], note["transition"]
            head = f"- RA1 ({p} + {q}, t = {t})"
            if note.get("feed_empty"):
                lines.append(f"{head}: {p} has no input transition, so {t} fires at most "
                             f"M0({p}) times. The original net is NOT live.")
                verdict["live"] = False
            if not note.get("q_only_t"):
                lines.append(f"{head}: {q} has other input transitions; reversibility does "
                             "not transfer (only 'not reversible' does).")
                unknown("reversible")
                continue
            drains = sorted_ids(t2 for t2 in note.get("drain", []) if t2 in fired)
            proxies = sorted_ids(t2 for t2 in note.get("drain_proxy", []) if t2 in fired)
            feed_fires = note.get("feed_fired") or any(t2 in fired for t2 in note.get("feed", []))
            never_marked = (note.get("m0_p", 0) == 0 and not feed_fires
                            and not note.get("feed_lost"))
            if drains:
                lines.append(f"{head}: {q} can be emptied ({', '.join(drains)} fires in "
                             "this graph). Reversibility transfers.")
            elif note.get("drain_fired"):
                lines.append(f"{head}: {q} can be emptied (an output transition of {q}, "
                             "removed by a later reduction, was checked to fire before its "
                             "removal). Reversibility transfers.")
            elif proxies:
                lines.append(f"{head}: {q} can be emptied ({', '.join(proxies)} fires in this "
                             "graph, so the output transition of {q} removed by a later RA1 "
                             "fired). Reversibility transfers.".replace("{q}", q))
            elif never_marked:
                lines.append(f"{head}: {p} is never marked, so {t} never fires. "
                             "Reversibility transfers.")
            elif note.get("drain_lost") or note.get("feed_lost") or note.get("unknown"):
                lines.append(f"{head}: a transition used by the reversibility condition was "
                             "removed by a later reduction and could not be checked; check it "
                             "on the net obtained right after RA1.")
                unknown("reversible")
            else:
                lines.append(f"{head}: no output transition of {q} "
                             f"({', '.join(note.get('drain', [])) or 'none'}) fires in this graph, "
                             f"so tokens moved by {t} cannot leave {q}. The original net is "
                             "NOT reversible.")
                verdict["reversible"] = False
        elif rule == "RA2":
            head = f"- RA2 ({note['t1']} + {note['transition']}, place {note['place']})"
            if note.get("covered") is not True:
                lines.append(f"{head}: no P-semiflow covers {note['place']}; {note['t1']} may "
                             f"fire repeatedly without {note['transition']}, so boundedness "
                             "does not transfer.")
                unknown("bounded")
            if note.get("prefired"):
                lines.append(f"{head}: {note['transition']} was pre-fired (initial tokens in "
                             f"{note['place']}); reversibility does not transfer.")
                unknown("reversible")
        elif rule == "RC2":
            lines.append(f"- RC2 generalized (removed {note['transition']}): liveness does not "
                         "transfer (only 'not live' does).")
            unknown("live")
    text = {True: "YES", False: "NO", None: "cannot be concluded (check the original net)"}
    lines.append(f"Original net bounded: {text[verdict['bounded']]}")
    lines.append(f"Original net live: {text[verdict['live']]}")
    lines.append(f"Original net reversible: {text[verdict['reversible']]}")
    return lines, verdict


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
    suffix = " (this reduced net)" if result.reduction_notes else ""
    lines.append(f"Live{suffix}: {'YES' if properties.is_live else 'NO'}")
    lines.append(f"Reversible{suffix}: {'YES' if properties.is_reversible else 'NO'}")
    lines.append("")

    transfer_lines, _ = transfer_report(result, properties)
    if transfer_lines:
        lines += transfer_lines
        lines.append("")

    lines.append("Criteria used:")
    lines.append(
        "- Live iff every transition can fire in every TERMINAL strongly connected component."
    )
    lines.append(
        "- Reversible iff the reachability graph consists of one strongly connected component."
    )
    lines.append("")

    for index, component in enumerate(properties.components, start=1):
        fireable = sorted_ids(properties.transition_ids_by_component[index - 1])
        missing = sorted_ids(properties.missing_transition_ids_by_component[index - 1])

        def display_transition(transition_id: str) -> str:
            label = result.transition_labels.get(transition_id, transition_id)
            if label == transition_id:
                return transition_id
            return f"{label} ({transition_id})"

        lines.append(f"SCC {index} ({'terminal' if index-1 in properties.terminal_components else 'nonterminal'})")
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
            "Missing locally (decisive only in terminal SCCs): "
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
        missing = sorted_ids(properties.missing_transition_ids_by_component[index - 1])
        missing_display = []
        for transition_id in missing:
            label = result.transition_labels.get(transition_id, transition_id)
            missing_display.append(
                transition_id if label == transition_id else f"{label} ({transition_id})"
            )

        with dot.subgraph(name=f"cluster_scc_{index}") as subgraph:
            subgraph.attr(
                label=(
                    f"SCC {index} ({'terminal' if index-1 in properties.terminal_components else 'nonterminal'})"
                    + (f" | locally missing: {', '.join(missing_display)}" if missing_display else "")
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
                f"strictly covers ancestor {result.unbounded_previous_label}.\n"
            )


def marking_label_key(label: str) -> int:
    if label.startswith("m"):
        try:
            return int(label[1:])
        except ValueError:
            return 0

    return 0