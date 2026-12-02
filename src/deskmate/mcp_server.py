"""deskmate as an MCP server, for Claude Desktop, Claude Code or any MCP client."""

import functools
from typing import Any, Callable

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import __version__
from .powershell import DeskmateError
from .tools import TOOLS, ToolSpec

INSTRUCTIONS = """\
deskmate controls the Windows PC the user is sitting at: screen brightness,
volume and media playback, YouTube and Google, websites, apps, keyboard
languages, dark mode and the screen lock.

- The user may speak any language (for example Serbian: "pojačaj osvjetljenje",
  "pusti Bajagu na YouTube-u"). Reply in the language they used.
- Relative requests ("brighter", "a bit quieter") -> change_brightness /
  change_volume. A number ("volume 30") -> set_brightness / set_volume.
- "On the monitor" / "on the big screen" means screen="external";
  "on the laptop" means screen="laptop".
- Call get_status when you need current values.
- After an action, confirm in one short sentence.
"""


def _expose(spec: ToolSpec) -> Callable[..., Any]:
    """Wrap a tool so its errors reach the model as readable messages.

    MCP SDK 2 hides the text of unexpected exceptions from the client; a
    ToolError is passed through, so the model can explain what went wrong.
    """

    @functools.wraps(spec.function)
    def call(*args: Any, **kwargs: Any) -> Any:
        try:
            return spec.function(*args, **kwargs)
        except DeskmateError as exc:
            raise ToolError(str(exc)) from exc

    return call


def build_server() -> MCPServer:
    server = MCPServer("deskmate", instructions=INSTRUCTIONS, version=__version__)
    for spec in TOOLS:
        server.add_tool(
            _expose(spec),
            name=spec.name,
            annotations=ToolAnnotations(
                read_only_hint=spec.read_only,
                destructive_hint=spec.destructive,
                idempotent_hint=spec.idempotent,
                open_world_hint=spec.open_world,
            ),
        )
    return server


def main() -> None:
    build_server().run()  # stdio


if __name__ == "__main__":
    main()
