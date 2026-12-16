"""Local MCP entry point for the simulated room."""
from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ToolAnnotations

from rover import Action, Simulator

room = Simulator()
server = FastMCP("Alena Rover", host="127.0.0.1", port=8765, stateless_http=True)


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def observe() -> Image:
    """Get the simulated map. North is up. Orange arrow is rover, green is goal, dark cells are walls."""
    return Image(data=room.snapshot(), format="png")


@server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                         idempotentHint=False, openWorldHint=False))
def step(action: Action) -> dict[str, str | int | bool]:
    """Simulate one cell forward/back, a quarter turn left/right or stop. Each step ends stopped."""
    return room.step(action)


if __name__ == "__main__":
    server.run(transport="streamable-http")
