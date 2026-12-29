"""Calls the tool through a real MCP client, connected in-process."""

import asyncio
import base64

from conftest import PNG
from mcp import Client

from comfyui_image_mcp.server import build_server
from comfyui_image_mcp.workflow import Workflow


def call(fake, **arguments):
    async def run():
        async with Client(build_server(fake.client(), Workflow.bundled())) as client:
            return await client.call_tool("comfy_generate_image", arguments)

    return asyncio.run(run())


def test_returns_the_image(fake):
    result = call(fake, prompt="a red fox", seed=7)
    assert not result.is_error
    [image] = result.content
    assert (image.type, image.mime_type, base64.b64decode(image.data)) == ("image", "image/png", PNG)
    [graph] = fake.queued
    assert graph["67"]["inputs"]["text"] == "a red fox"
    assert graph["70"]["inputs"]["seed"] == 7


def test_the_model_sees_why_it_failed(fake):
    fake.down = True
    result = call(fake, prompt="a red fox")
    assert result.is_error
    assert "Cannot reach ComfyUI at http://comfy.test" in result.content[0].text
