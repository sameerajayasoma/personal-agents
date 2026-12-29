import pytest

from comfyui_image_mcp import cli
from comfyui_image_mcp.workflow import BUNDLED_PROMPT_NODE, BUNDLED_WORKFLOW


@pytest.fixture
def started(monkeypatch):
    """Record how the server would start, without starting it."""
    calls = []
    monkeypatch.setattr("mcp.server.mcpserver.MCPServer.run", lambda self, **options: calls.append(options))
    return calls


def test_listens_only_on_this_machine_by_default(started):
    cli.main([])
    assert started == [{"transport": "streamable-http", "host": "127.0.0.1", "port": 7999}]


def test_the_comfyui_address_can_come_from_the_environment(monkeypatch):
    def address(*argv):
        return cli.build_parser().parse_args(argv).comfy_url

    monkeypatch.delenv("COMFYUI_URL", raising=False)
    assert address() == "http://127.0.0.1:8188"
    monkeypatch.setenv("COMFYUI_URL", "http://gpu:8188")
    assert address() == "http://gpu:8188"
    assert address("--comfy-url", "http://other:8188") == "http://other:8188"


def test_own_workflow(started):
    cli.main(["--workflow", str(BUNDLED_WORKFLOW), "--prompt-node", BUNDLED_PROMPT_NODE, "--port", "9000"])
    assert started[0]["port"] == 9000


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["--workflow", "w.json"], "--workflow needs --prompt-node"),
        (["--prompt-node", "1"], "only work with --workflow"),
        (["--workflow", "missing.json", "--prompt-node", "1"], "Cannot read workflow"),
    ],
)
def test_bad_options_stop_with_a_message(started, capsys, argv, message):
    with pytest.raises(SystemExit):
        cli.main(argv)
    assert message in capsys.readouterr().err
    assert not started
