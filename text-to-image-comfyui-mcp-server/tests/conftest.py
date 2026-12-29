"""A fake ComfyUI, so tests need no GPU, model files or network."""

import json

import httpx
import pytest

from comfyui_image_mcp.comfy import ComfyUI

PNG = b"\x89PNG fake image"
DONE = {
    "outputs": {"9": {"images": [{"filename": "a b&c.png", "subfolder": "x", "type": "output"}]}},
    "status": {"status_str": "success"},
}


class FakeComfyUI:
    def __init__(self):
        self.queued = []  # the graphs sent to /prompt
        self.viewed = []  # the query of each /view request
        self.history = [{}, {"p1": DONE}]  # one answer per poll; the last one repeats
        self.rejection = None
        self.down = False

    def __call__(self, request):
        if self.down:
            raise httpx.ConnectError("connection refused", request=request)
        if request.url.path == "/prompt":
            if self.rejection:
                return httpx.Response(400, json=self.rejection)
            self.queued.append(json.loads(request.content)["prompt"])
            return httpx.Response(200, json={"prompt_id": "p1"})
        if request.url.path == "/history/p1":
            answer = self.history.pop(0) if len(self.history) > 1 else self.history[0]
            if isinstance(answer, Exception):
                raise answer
            return httpx.Response(200, json=answer)
        if request.url.path == "/view":
            self.viewed.append(dict(request.url.params))
            return httpx.Response(200, content=PNG, headers={"content-type": "image/png"})
        return httpx.Response(404)

    def client(self, **options):
        options = {"timeout": 5, "poll_every": 0} | options
        return ComfyUI("http://comfy.test", transport=httpx.MockTransport(self), **options)


@pytest.fixture
def fake():
    return FakeComfyUI()
