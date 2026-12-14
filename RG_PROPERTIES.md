# Reachability-graph properties

A complete finite reachability graph is available only for Untimed PN.

- Live iff every transition labels an arc in every **terminal** SCC (a component with no outgoing edge to another component). Nonterminal SCCs can reach terminal ones; missing labels in a nonterminal SCC do not by themselves imply non-liveness.
- Reversible iff the RG has exactly one SCC, since every discovered marking is reachable from the initial marking.

The SCC implementation uses iterative Kosaraju, avoiding recursion limits. Reports and Graphviz clusters distinguish terminal and nonterminal SCCs. Properties are not concluded from a partial RG.

Unboundedness is inferred only for monotone nets (regular/reading arcs, no conflict-resolution sets or inhibitors) when a newly discovered marking strictly covers an ancestor on its discovery path. A mere comparison with an unrelated reachable marking is insufficient. For other nets, finite exploration can prove boundedness if it completes, but the monotonicity shortcut is disabled. A stopped partial exploration is not an unboundedness proof.
