"""The MCP server and its one tool."""

from importlib.metadata import version

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from .comfy import ComfyUI, ComfyUIError
from .workflow import Workflow, WorkflowError


def build_server(comfy: ComfyUI, workflow: Workflow) -> MCPServer:
    mcp = MCPServer("comfyui", version=version("comfyui-image-mcp"))

    @mcp.tool()
    def comfy_generate_image(prompt: str, seed: int | None = None) -> Image:
        """Generate an image from a text prompt with the user's own ComfyUI.

        Args:
            prompt: What the image should show.
            seed: Optional. The same prompt and seed give the same image, so pass a new seed for a variation.
        """
        try:
            image = comfy.generate(workflow.fill(prompt, seed))
        except (ComfyUIError, WorkflowError) as exc:
            # The SDK shows the model a ToolError's message, and hides any other exception's.
            raise ToolError(str(exc)) from exc
        return Image(data=image.data, format=image.format)

    return mcp
