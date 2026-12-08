"""Exact search for the best compatible set of applications, with a node cap.

Two applications are compatible when they claim no common line unit and do
not share an exclusivity group.

Ranking, best first:
  1. largest total saving
  2. highest total priority
  3. lexicographically smallest sorted rule IDs

Candidates are explored best-saving first. A branch is pruned only when even
taking every remaining candidate cannot reach the best saving found so far.
The test is strict, so ties are still explored and the tie-break applies.
The bound is a precomputed suffix sum, so each node costs O(1).

When the node cap is reached the search stops and returns the best
combination found so far with truncated=True. The total may then be
non-optimal, and the trace reports it.
"""
from dataclasses import dataclass

DEFAULT_NODE_CAP = 50_000


@dataclass
class SearchResult:
    chosen: list
    truncated: bool
    nodes: int


def _compatible(app, used_units, used_groups):
    if app.group is not None and app.group in used_groups:
        return False
    return used_units.isdisjoint(app.units)


def best_combination(apps, node_cap=DEFAULT_NODE_CAP):
    cands = sorted(apps, key=lambda a: (-a.saving, -a.priority, a.rule_id))
    n = len(cands)
    # suffix[i] = total saving of cands[i:], an upper bound on what is left.
    suffix = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        suffix[i] = suffix[i + 1] + cands[i].saving

    best = {"key": (0, 0, ()), "chosen": []}
    nodes = [0]
    truncated = [False]

    def dfs(i, chosen, used_units, used_groups, saving):
        nodes[0] += 1
        if nodes[0] > node_cap:
            truncated[0] = True
            return
        if i == n:
            key = (
                -saving,
                -sum(a.priority for a in chosen),
                tuple(sorted(a.rule_id for a in chosen)),
            )
            if key < best["key"]:
                best["key"] = key
                best["chosen"] = list(chosen)
            return

        if saving + suffix[i] < -best["key"][0]:
            return

        a = cands[i]
        if _compatible(a, used_units, used_groups):
            chosen.append(a)
            dfs(
                i + 1,
                chosen,
                used_units | set(a.units),
                used_groups | ({a.group} if a.group is not None else set()),
                saving + a.saving,
            )
            chosen.pop()
        dfs(i + 1, chosen, used_units, used_groups, saving)

    dfs(0, [], set(), set(), 0)
    return SearchResult(chosen=best["chosen"], truncated=truncated[0], nodes=nodes[0])
