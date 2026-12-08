"""Exact search for the best compatible set of applications.

Branch-and-bound over applications. Two applications are compatible when
they claim no common line unit and do not share an exclusivity group.

Ranking, best first:
  1. largest total saving
  2. highest total priority
  3. lexicographically smallest sorted rule IDs

Candidates are explored in a fixed order (priority desc, rule ID asc), so
the same input always gives the same answer.
"""
from dataclasses import dataclass


@dataclass
class SearchResult:
    chosen: list
    truncated: bool
    nodes: int


def _compatible(app, used_units, used_groups):
    if app.group is not None and app.group in used_groups:
        return False
    return used_units.isdisjoint(app.units)


def best_combination(apps, node_cap=200_000):
    cands = sorted(apps, key=lambda a: (-a.priority, a.rule_id))
    n = len(cands)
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

        best_saving = -best["key"][0]
        # Optimistic bound: everything still compatible with what is chosen.
        bound = saving + sum(
            a.saving for a in cands[i:] if _compatible(a, used_units, used_groups)
        )
        if bound < best_saving:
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
