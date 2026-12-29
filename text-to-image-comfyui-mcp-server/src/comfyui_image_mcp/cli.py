"""Command line: read the options and start the server."""

import argparse
import os
from importlib.metadata import version
from pathlib import Path

from .comfy import ComfyUI
from .server import build_server
from .workflow import Workflow, WorkflowError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="comfyui-image-mcp",
        description="An MCP server that lets a chat app generate images with your own ComfyUI.",
    )
    add = parser.add_argument
    add("--version", action="version", version=version("comfyui-image-mcp"))
    add("--host", default="127.0.0.1", help="address to listen on; 0.0.0.0 lets others connect (default: %(default)s)")
    add("--port", type=int, default=7999, help="port to listen on (default: %(default)s)")
    add(
        "--comfy-url",
        default=os.environ.get("COMFYUI_URL") or "http://127.0.0.1:8188",
        help="where ComfyUI is running; the COMFYUI_URL variable sets it too (default: %(default)s)",
    )
    add("--timeout", type=float, default=900, help="seconds to wait for one image (default: %(default)s)")

    own = parser.add_argument_group("use your own workflow")
    own.add_argument("--workflow", type=Path, help="workflow file, exported from ComfyUI in the API format")
    own.add_argument("--prompt-node", help="id of the node whose text is the prompt; needed with --workflow")
    own.add_argument("--seed-node", help="id of the node that holds the seed")
    return parser


def load_workflow(args: argparse.Namespace) -> Workflow:
    if args.workflow is None:
        if args.prompt_node or args.seed_node:
            raise WorkflowError("--prompt-node and --seed-node only work with --workflow.")
        return Workflow.bundled()
    if args.prompt_node is None:
        raise WorkflowError("--workflow needs --prompt-node.")
    return Workflow.load(args.workflow, args.prompt_node, args.seed_node)


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        workflow = load_workflow(args)
    except WorkflowError as exc:
        parser.error(str(exc))
    server = build_server(ComfyUI(args.comfy_url, timeout=args.timeout), workflow)
    server.run(transport="streamable-http", host=args.host, port=args.port)
