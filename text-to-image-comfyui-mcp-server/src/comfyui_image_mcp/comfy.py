"""A small client for the ComfyUI HTTP API: queue a workflow, wait, fetch the image."""

import time
from dataclasses import dataclass
from typing import Any

import httpx


class ComfyUIError(Exception):
    """ComfyUI could not be reached, or could not produce an image."""


@dataclass(frozen=True)
class GeneratedImage:
    data: bytes
    format: str  # "png", "webp", ...


class ComfyUI:
    def __init__(
        self,
        url: str,
        *,
        timeout: float = 900,
        poll_every: float = 2,
        transport: httpx.BaseTransport | None = None,
    ):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.poll_every = poll_every
        self._http = httpx.Client(base_url=self.url, timeout=30, transport=transport)

    def generate(self, graph: dict[str, Any]) -> GeneratedImage:
        """Run a workflow and return the first image it produces."""
        try:
            prompt_id = self._queue(graph)
            outputs = self._wait(prompt_id)
            for output in outputs.values():
                for image in (output or {}).get("images") or []:
                    return self._fetch(image)
        except httpx.HTTPStatusError as exc:
            raise ComfyUIError(f"ComfyUI answered {exc.request.url.path} with {exc.response.status_code}.") from exc
        except httpx.HTTPError as exc:
            raise ComfyUIError(f"Cannot reach ComfyUI at {self.url}. Is it running? ({exc})") from exc
        raise ComfyUIError("The workflow finished but produced no image.")

    def _queue(self, graph: dict[str, Any]) -> str:
        response = self._http.post("/prompt", json={"prompt": graph})
        if response.status_code == 400:
            raise ComfyUIError(f"ComfyUI rejected the workflow: {_rejection(response)}")
        response.raise_for_status()
        return response.json()["prompt_id"]

    def _wait(self, prompt_id: str) -> dict[str, Any]:
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            try:
                response = self._http.get(f"/history/{prompt_id}")
            except httpx.ReadTimeout:
                continue  # ComfyUI can stall while it loads a model
            response.raise_for_status()
            entry = response.json().get(prompt_id)
            if entry:
                # Check for failure first: a failed job has (empty) outputs too.
                status = entry.get("status") or {}
                if status.get("status_str") == "error":
                    raise ComfyUIError(f"ComfyUI could not finish the image: {_failure(status)}")
                if "outputs" in entry:
                    return entry["outputs"] or {}
            time.sleep(self.poll_every)
        raise ComfyUIError(f"No image after {self.timeout:g} seconds. ComfyUI may still be working on it.")

    def _fetch(self, image: dict[str, str]) -> GeneratedImage:
        response = self._http.get(
            "/view",
            params={
                "filename": image["filename"],
                "subfolder": image.get("subfolder", ""),
                "type": image.get("type", "output"),
            },
        )
        response.raise_for_status()
        kind, _, subtype = response.headers.get("content-type", "").partition(";")[0].partition("/")
        return GeneratedImage(response.content, subtype if kind == "image" else "png")


def _rejection(response: httpx.Response) -> str:
    """Say why /prompt refused the workflow, such as a model file that is not installed."""
    try:
        body = response.json()
        reasons = [body["error"]["message"]]
        for node in (body.get("node_errors") or {}).values():
            reasons += [f"{node['class_type']}: {e['message']} ({e['details']})" for e in node["errors"]]
        return "; ".join(reasons)
    except (ValueError, KeyError, TypeError, AttributeError):
        return response.text


def _failure(status: dict[str, Any]) -> str:
    for event, data in status.get("messages") or []:
        if event == "execution_error":
            return f"{data.get('node_type')}: {str(data.get('exception_message')).strip()}"
        if event == "execution_interrupted":
            return "the job was cancelled."
    return "no reason given. Check the ComfyUI log."
