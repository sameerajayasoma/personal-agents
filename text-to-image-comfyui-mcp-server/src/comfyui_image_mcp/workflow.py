"""Loads a ComfyUI workflow and fills in the prompt and seed."""

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BUNDLED_WORKFLOW = Path(__file__).parent / "workflows" / "z_image_turbo.json"
BUNDLED_PROMPT_NODE = "67"  # the CLIPTextEncode with the positive prompt
BUNDLED_SEED_NODE = "70"  # the KSampler

SEED_INPUTS = ("seed", "noise_seed")  # KSampler uses the first, RandomNoise the second


class WorkflowError(Exception):
    """The workflow file, or what was asked of it, does not fit."""


@dataclass(frozen=True)
class Workflow:
    graph: dict[str, Any]
    prompt_node: str
    seed_node: str | None = None

    @classmethod
    def bundled(cls) -> "Workflow":
        return cls.load(BUNDLED_WORKFLOW, BUNDLED_PROMPT_NODE, BUNDLED_SEED_NODE)

    @classmethod
    def load(cls, path: Path, prompt_node: str, seed_node: str | None = None) -> "Workflow":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise WorkflowError(f"Cannot read workflow {path}: {exc.strerror}") from exc
        except ValueError as exc:
            raise WorkflowError(f"Workflow {path} is not valid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise WorkflowError(f"Workflow {path} is not a ComfyUI workflow.")

        # A file can hold the API graph on its own or under "prompt".
        graph = data.get("prompt", data)
        if not isinstance(graph, dict) or "nodes" in graph:
            raise WorkflowError(f"Workflow {path} is in the editor format. Export it from ComfyUI in the API format.")

        workflow = cls(graph, prompt_node, seed_node)
        if "text" not in workflow._inputs(prompt_node):
            raise WorkflowError(f"Node {prompt_node} in {path} has no text input for the prompt.")
        if seed_node is not None and workflow._seed_input() is None:
            raise WorkflowError(f"Node {seed_node} in {path} has no seed input.")
        return workflow

    def fill(self, prompt: str, seed: int | None = None) -> dict[str, Any]:
        """Return a copy of the graph with this prompt, and this seed if one is given."""
        graph = copy.deepcopy(self.graph)
        graph[self.prompt_node]["inputs"]["text"] = prompt
        if seed is not None:
            name = self._seed_input()
            if name is None:
                raise WorkflowError("This workflow has no seed setting. Leave the seed out.")
            graph[self.seed_node]["inputs"][name] = seed
        return graph

    def _inputs(self, node_id: str | None) -> dict[str, Any]:
        node = self.graph.get(node_id)
        inputs = node.get("inputs") if isinstance(node, dict) else None
        return inputs if isinstance(inputs, dict) else {}

    def _seed_input(self) -> str | None:
        inputs = self._inputs(self.seed_node)
        return next((name for name in SEED_INPUTS if name in inputs), None)
