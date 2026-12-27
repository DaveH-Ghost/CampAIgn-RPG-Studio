"""Studio-side tidying of engine command messages."""

from backend.messages import strip_cli_hints


def test_strip_cli_hints_removes_console_tips():
    assert (
        strip_cli_hints(
            "Created object obj_x \"X\" at (0, 3). Use 'objects' or 'list' to see all object ids."
        )
        == 'Created object obj_x "X" at (0, 3).'
    )
    assert (
        strip_cli_hints("Agent 'agent_9' not found. Use 'agents' or 'list' to look up ids.")
        == "Agent 'agent_9' not found."
    )
    assert strip_cli_hints("Nothing to strip.") == "Nothing to strip."


def test_strip_memory_tag():
    assert (
        strip_cli_hints('Created agent agent_goblin_02 "Goblin" at (8, 4). memory=recent_turns')
        == 'Created agent agent_goblin_02 "Goblin" at (8, 4).'
    )
