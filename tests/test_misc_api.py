"""Studio-side tidying of engine command messages."""

from backend.api.misc import strip_cli_hints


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
