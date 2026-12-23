from confida_integra_mcp.graph import traverse

E = [
    {"id": "1", "source_system": "A", "destination_system": "B"},
    {"id": "2", "source_system": "A", "destination_system": "C"},
    {"id": "3", "source_system": "B", "destination_system": "D"},
    {"id": "4", "source_system": "C", "destination_system": "D"},
    {"id": "5", "source_system": "D", "destination_system": "A"},  # cycle
    {"id": "6", "source_system": "X", "destination_system": "A"},
    {"id": "7", "source_system": "B", "destination_system": "B"},  # self loop
]


def ids(t):
    return [[r["id"] for r in lv.integrations] for lv in t.levels]


def test_downstream_levels_and_cycle_terminates():
    t = traverse(E, "A", "downstream", 3, 50)
    assert [lv.systems for lv in t.levels] == [["B", "C"], ["D"]]
    assert ids(t) == [["1", "2"], ["3", "4"]]
    assert not t.truncated


def test_upstream():
    t = traverse(E, "A", "upstream", 2, 50)
    assert [lv.systems for lv in t.levels] == [["D", "X"], ["B", "C"]]


def test_both_directions():
    t = traverse(E, "D", "both", 1, 50)
    assert t.levels[0].systems == ["A", "B", "C"]


def test_root_matches_case_insensitively():
    assert traverse(E, "a", "downstream", 1, 50).levels[0].systems == ["B", "C"]


def test_depth_limits_the_walk():
    assert len(traverse(E, "A", "downstream", 1, 50).levels) == 1


def test_budget_cuts_a_level_and_marks_truncated():
    t = traverse(E, "A", "downstream", 3, 1)
    assert ids(t) == [["1"]] and t.levels[0].systems == ["B"]
    assert t.truncated


def test_budget_spent_exactly_with_more_beyond_is_truncated():
    t = traverse(E, "A", "downstream", 3, 2)
    assert ids(t) == [["1", "2"]]
    assert t.truncated


def test_budget_spent_exactly_at_the_last_level_is_not_truncated():
    t = traverse(E, "A", "downstream", 1, 2)
    assert ids(t) == [["1", "2"]]
    assert not t.truncated


def test_unknown_root_reaches_nothing():
    t = traverse(E, "nope", "both", 3, 50)
    assert t.levels == [] and not t.truncated


# ── trim: cutting a server-side walk to the adapter's budget ────────────────

def _lv(depth, systems, *edges):
    from confida_integra_mcp.graph import Level
    return Level(depth=depth, systems=list(systems),
                 integrations=[{"id": i, "source_system": s, "destination_system": d}
                               for i, s, d in edges])


def test_trim_within_budget_keeps_everything():
    from confida_integra_mcp.graph import trim
    levels = [_lv(1, ["B", "C"], ("1", "A", "B"), ("2", "A", "C")), _lv(2, ["D"], ("3", "B", "D"))]
    t = trim(levels, "A", 10, False)
    assert [lv.systems for lv in t.levels] == [["B", "C"], ["D"]] and not t.truncated
    assert trim(levels, "A", 10, True).truncated        # the server's own cut is passed on


def test_trim_cuts_a_level_and_its_systems():
    from confida_integra_mcp.graph import trim
    levels = [_lv(1, ["B", "C"], ("1", "A", "B"), ("2", "a", "C")), _lv(2, ["D"], ("3", "B", "D"))]
    t = trim(levels, "A", 1, False)
    assert len(t.levels) == 1 and t.levels[0].systems == ["B"] and t.truncated
    assert [r["id"] for r in t.levels[0].integrations] == ["1"]


def test_trim_budget_met_exactly():
    from confida_integra_mcp.graph import trim
    one = [_lv(1, ["B", "C"], ("1", "A", "B"), ("2", "A", "C"))]
    assert not trim(one, "A", 2, False).truncated
    more = one + [_lv(2, ["D"], ("3", "B", "D"))]
    t = trim(more, "A", 2, False)
    assert t.truncated and len(t.levels) == 1
