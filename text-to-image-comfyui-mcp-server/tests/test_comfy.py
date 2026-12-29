import httpx
import pytest
from conftest import PNG

from comfyui_image_mcp.comfy import ComfyUIError


def failed(*messages):
    # ComfyUI reports a failed job with empty outputs next to the error.
    return [{"p1": {"outputs": {}, "status": {"status_str": "error", "messages": list(messages)}}}]


def test_waits_for_the_image_and_fetches_it(fake):
    image = fake.client().generate({"1": {}})
    assert (image.data, image.format) == (PNG, "png")
    assert fake.queued == [{"1": {}}]
    assert fake.viewed == [{"filename": "a b&c.png", "subfolder": "x", "type": "output"}]


def test_a_failed_job_is_an_error(fake):
    fake.history = failed(
        ["execution_start", {}],
        ["execution_error", {"node_type": "KSampler", "exception_message": "out of memory\n"}],
    )
    with pytest.raises(ComfyUIError, match="KSampler: out of memory$"):
        fake.client().generate({})


def test_a_cancelled_job_is_an_error(fake):
    fake.history = failed(["execution_interrupted", {}])
    with pytest.raises(ComfyUIError, match="cancelled"):
        fake.client().generate({})


def test_a_failure_without_details_is_an_error(fake):
    fake.history = failed()
    with pytest.raises(ComfyUIError, match="ComfyUI log"):
        fake.client().generate({})


def test_a_missing_model_is_named(fake):
    fake.rejection = {
        "error": {"message": "Prompt outputs failed validation"},
        "node_errors": {
            "66": {
                "class_type": "UNETLoader",
                "errors": [{"message": "Value not in list", "details": "unet_name: 'z.safetensors' not in []"}],
            }
        },
    }
    with pytest.raises(ComfyUIError, match="UNETLoader: Value not in list .*z.safetensors"):
        fake.client().generate({})


def test_no_image_is_an_error(fake):
    fake.history = [{"p1": {"outputs": {"9": {"text": ["hi"]}}, "status": {"status_str": "success"}}}]
    with pytest.raises(ComfyUIError, match="no image"):
        fake.client().generate({})


def test_comfyui_not_running(fake):
    fake.down = True
    with pytest.raises(ComfyUIError, match="Cannot reach ComfyUI at http://comfy.test"):
        fake.client().generate({})


def test_a_stalled_poll_is_retried(fake):
    fake.history.insert(0, httpx.ReadTimeout("slow"))
    assert fake.client().generate({}).data == PNG


def test_gives_up_after_the_timeout(fake):
    fake.history = [{}]
    with pytest.raises(ComfyUIError, match="No image after 0.05 seconds"):
        fake.client(timeout=0.05).generate({})
