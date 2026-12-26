"""A real, loopback-only MCP service confined to the disposable test folder."""
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

project = Path(sys.argv[1]).resolve()
server = FastMCP("Kiln QA filesystem", host="127.0.0.1", port=int(sys.argv[2]))


def checked(path: str):
    file = Path(path).resolve()
    if file.parent != project or file.name != "test.txt":
        raise ValueError("Outside test folder")
    return file


@server.tool()
def read_text_file(path: str) -> str:
    return checked(path).read_text(encoding="utf8")


@server.tool()
def write_file(path: str, content: str) -> str:
    checked(path).write_text(content, encoding="utf8")
    return "Saved"


server.run(transport="streamable-http")
