import json

import pytest

from comfyui_image_mcp.workflow import Workflow, WorkflowError

GRAPH = {"1": {"inputs": {"text": "old"}}, "2": {"inputs": {"noise_seed": 1}}, "3": {"inputs": {}}}


@pytest.fixture
def save(tmp_path):
    def write(content):
        path = tmp_path / "workflow.json"
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        return path

    return write


def test_the_bundled_workflow_takes_a_prompt_and_seed():
    workflow = Workflow.bundled()
    graph = workflow.fill("a red fox", 7)
    assert graph["67"]["inputs"]["text"] == "a red fox"
    assert graph["70"]["inputs"]["seed"] == 7


def test_filling_leaves_the_original_alone():
    workflow = Workflow.bundled()
    workflow.fill("a red fox", 7)
    assert workflow.graph["67"]["inputs"]["text"] != "a red fox"
    assert workflow.fill("another")["70"]["inputs"]["seed"] == workflow.graph["70"]["inputs"]["seed"]


@pytest.mark.parametrize("content", [GRAPH, {"prompt": GRAPH}])
def test_own_workflow(save, content):
    graph = Workflow.load(save(content), "1", "2").fill("new", 5)
    assert graph["1"]["inputs"]["text"] == "new"
    assert graph["2"]["inputs"]["noise_seed"] == 5


def test_a_seed_needs_a_seed_node(save):
    workflow = Workflow.load(save(GRAPH), "1")
    assert workflow.fill("new")["1"]["inputs"]["text"] == "new"
    with pytest.raises(WorkflowError, match="no seed setting"):
        workflow.fill("new", 5)


@pytest.mark.parametrize(
    ("content", "nodes", "message"),
    [
        ("{", ("1",), "not valid JSON"),
        ([], ("1",), "not a ComfyUI workflow"),
        ({"nodes": [], "links": []}, ("1",), "editor format"),
        (GRAPH, ("99",), "Node 99 .* no text input"),
        (GRAPH, ("3",), "Node 3 .* no text input"),
        (GRAPH, ("1", "3"), "Node 3 .* no seed input"),
    ],
)
def test_a_bad_workflow_is_refused(save, content, nodes, message):
    with pytest.raises(WorkflowError, match=message):
        Workflow.load(save(content), *nodes)


def test_a_missing_file_is_refused(tmp_path):
    with pytest.raises(WorkflowError, match="Cannot read"):
        Workflow.load(tmp_path / "none.json", "1")
