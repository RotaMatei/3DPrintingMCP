"""Stage 1 proof: a one-tool server that asks a form question."""

from typing import Annotated, Literal

from mcp.server.elicitation import AcceptedElicitation, ElicitationResult
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.resolve import Elicit, Resolve
from pydantic import BaseModel

server = MCPServer("elicit-proof")


class Answer(BaseModel):
    nozzle: Literal["0.2", "0.4", "0.6"]


def ask(brand: str) -> Elicit[Answer]:
    return Elicit(f"Which nozzle does your {brand} have?", Answer)


@server.tool()
def pick_nozzle(brand: str, answer: Annotated[ElicitationResult[Answer], Resolve(ask)], ctx: Context) -> str:
    """Ask the user which nozzle their printer has."""
    got = answer.data.nozzle if isinstance(answer, AcceptedElicitation) else None
    return f"action={answer.action} nozzle={got} protocol={ctx.protocol_version}"


if __name__ == "__main__":
    server.run("stdio")
