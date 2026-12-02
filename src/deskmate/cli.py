"""Command line: run the MCP server, or call any tool by hand.

    deskmate status                          current brightness, volume, ...
    deskmate tools                           list every tool
    deskmate call set_brightness level=40    call one tool
    deskmate call search_google query="weather Banja Luka" screen=external
    deskmate check                           compile the native helpers, change nothing
    deskmate mcp                             run the MCP server on stdio
"""

import argparse
import inspect
import json
import sys
from typing import Any

from . import __version__, tools
from .powershell import DeskmateError


def _parse_value(text: str) -> Any:
    """`40` -> 40, `true` -> True, anything that is not JSON stays a string."""
    try:
        return json.loads(text)
    except ValueError:
        return text


def _parse_args(pairs: list[str]) -> dict[str, Any]:
    args = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise SystemExit(f"arguments look like key=value, got {pair!r}")
        args[key] = _parse_value(value)
    return args


def _print(result: Any) -> None:
    print(json.dumps(result, indent=2, ensure_ascii=False))


def _summary(spec: tools.ToolSpec) -> str:
    signature = inspect.signature(spec.function)
    params = " ".join(f"{name}=" for name in signature.parameters)
    first_line = (spec.function.__doc__ or "").strip().splitlines()[0]
    return f"{spec.name:<26} {params:<22} {first_line}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="deskmate", description="Control your Windows PC by talking to an AI.")
    parser.add_argument("--version", action="version", version=f"deskmate {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="show brightness, volume, battery, keyboard, ...")
    commands.add_parser("tools", help="list every tool")
    call = commands.add_parser("call", help="call one tool: deskmate call <tool> key=value ...")
    call.add_argument("tool")
    call.add_argument("args", nargs="*", metavar="key=value")
    commands.add_parser("check", help="compile the native helpers without changing anything")
    commands.add_parser("mcp", help="run the MCP server on stdio")
    options = parser.parse_args(argv)

    if options.command == "mcp":
        from .mcp_server import main as serve  # imported here so the CLI starts fast

        serve()
        return 0
    if options.command == "tools":
        for spec in tools.TOOLS:
            print(_summary(spec))
        return 0

    try:
        if options.command == "status":
            _print(tools.get_status())
        elif options.command == "check":
            _print(tools.check())
        else:
            by_name = {spec.name: spec for spec in tools.TOOLS}
            if options.tool not in by_name:
                raise SystemExit(f"unknown tool {options.tool!r}; run `deskmate tools` to list them")
            try:
                result = by_name[options.tool].function(**_parse_args(options.args))
            except TypeError as exc:  # missing or unexpected argument
                raise SystemExit(f"{options.tool}: {exc}") from exc
            _print(result)
    except DeskmateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
