# comfyui-image-mcp

An MCP server that lets a chat app, such as Open WebUI, generate images with your own ComfyUI. It adds one tool, `comfy_generate_image`, which takes a prompt and an optional seed and shows the image in the chat.

## Run it locally

You need [uv](https://docs.astral.sh/uv/), which also installs Python for you (`brew install uv`), and a running [ComfyUI](https://github.com/comfyanonymous/ComfyUI).

Run every command from this folder.

1. **Get the model.** The built-in workflow uses Z-Image Turbo. Download these files from [Comfy-Org/z_image_turbo](https://huggingface.co/Comfy-Org/z_image_turbo/tree/main/split_files) into your ComfyUI `models` folder. To use a different model, see "Use your own workflow" below.

   | File | Folder |
   | --- | --- |
   | `z_image_turbo_bf16.safetensors` | `models/diffusion_models` |
   | `qwen_3_4b.safetensors` | `models/text_encoders` |
   | `ae.safetensors` | `models/vae` |

2. **Install.**

   ```
   uv sync
   ```

3. **Start the server.** It listens at `http://127.0.0.1:7999/mcp` and expects ComfyUI at `http://127.0.0.1:8188`. If yours is elsewhere, add `--comfy-url` or set `COMFYUI_URL`.

   ```
   uv run comfyui-image-mcp
   ```

To see every option, run `uv run comfyui-image-mcp --help`.

## Connect Open WebUI

1. As an admin, open Settings > Integrations > Tools and add an MCP connection.
2. Set the URL to `http://127.0.0.1:7999/mcp` and Auth to None. Verify the connection and save.
3. In a chat, turn the tool on under + > Tools.

**If Open WebUI runs in Docker or on another machine,** `127.0.0.1` does not reach this server. Start it with `--host 0.0.0.0`, and use your computer's address in the URL, or `http://host.docker.internal:7999/mcp` with Docker Desktop.

The server has no password. With `--host 0.0.0.0`, anyone on your network can use it to generate images, so only do this on a network you trust.

## Use your own workflow

In ComfyUI, export the workflow in the API format. Open the file and find two node ids: the node whose `text` is your prompt, and the node with the `seed` or `noise_seed`. Then:

```
uv run comfyui-image-mcp --workflow my-workflow.json --prompt-node 6 --seed-node 3
```

Leave out `--seed-node` if the workflow has no seed. If the workflow makes several images, the tool returns the first.

## Run it on OpenChoreo

Create a `deployment/service` component that builds this folder with the `dockerfile-builder` workflow. [workload.yaml](workload.yaml) declares the endpoint and sets `COMFYUI_URL`, which you can override for each environment. Its default suits a local cluster in Docker Desktop, with ComfyUI on the same machine.

Components in the same project connect to `http://<component-name>:7999/mcp`. To let other projects connect, add `visibility: [namespace]` to the endpoint. Don't use `external`, because the server has no password.

## Seeds

Without a seed, the tool uses the one saved in the workflow, so the same prompt gives the same image every time. Ask for a different seed to get a variation.

## Develop

```
uv run pytest
uv build
```

The tests use a fake ComfyUI, so they need no GPU or model files. `uv build` puts the package in `dist/`.
