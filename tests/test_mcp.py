import asyncio

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from deskmate import tools
from deskmate.mcp_server import build_server
from deskmate.powershell import DeskmateError


def test_every_tool_is_served_with_its_hints():
    listed = {tool.name: tool for tool in asyncio.run(build_server().list_tools())}
    assert set(listed) == {spec.name for spec in tools.TOOLS}
    assert listed["get_status"].annotations.read_only_hint is True
    assert listed["remove_keyboard_language"].annotations.destructive_hint is True
    schema = listed["change_brightness"].input_schema
    assert schema["required"] == ["by"]
    assert schema["properties"]["display"]["enum"] == ["all", "laptop", "external"]


def test_tool_errors_reach_the_model_as_text(ps):
    def no_monitor(*_):
        raise DeskmateError("No external monitor answered over DDC/CI.")

    ps.results["Set-Brightness"] = no_monitor
    with pytest.raises(ToolError, match="DDC/CI"):
        asyncio.run(build_server().call_tool("set_brightness", {"level": 50, "display": "external"}))


def test_a_tool_call_goes_through(ps):
    ps.results["Set-Volume"] = {"volume": 30, "muted": False}
    result = asyncio.run(build_server().call_tool("set_volume", {"level": 30}))
    assert not result.is_error
    assert result.structured_content == {"volume": 30, "muted": False}
