# Reachability-graph properties

For a complete finite reachability graph of an **Untimed PN**, the Analysis menu now provides **Liveness and reversibility (SCCs)**.

The implementation uses the requested criteria:

- **Live** iff every transition can fire in every strongly connected component (SCC) of the reachability graph.
- **Reversible** iff the reachability graph contains exactly one SCC.

A transition is considered able to fire in an SCC if at least one reachability-graph edge corresponding to that transition leaves a marking belonging to the SCC. Since all markings in an SCC are mutually reachable, this implements the stated criterion.

The analysis generates:

- a text report listing SCCs, fireable transitions, and missing transitions;
- a PDF of the reachability graph with SCCs drawn as Graphviz clusters.

The property analysis is enabled only after a complete finite reachability graph has been generated. It is disabled for partial graphs and for timed Petri nets.
