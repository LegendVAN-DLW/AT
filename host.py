"""Upload a ComfyUI VIDEO using its configured temporary directory."""

from pathlib import Path
from tempfile import TemporaryDirectory

import folder_paths
from comfy_api.latest import Types, io

from .transfer import DEFAULT_UPLOAD_TIMEOUT, resolve_upload_url, upload_video

MAX_UPLOAD_TIMEOUT = 9999


class ATUploadToHost(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="ATUploadToHost",
            display_name="AT Upload to Host",
            category="AT",
            description="Uploads a VIDEO through the configured ComfyUI temp directory and returns its URL.",
            is_output_node=True,
            inputs=[
                io.Video.Input("video"),
                io.String.Input(
                    "upload_url",
                    default="",
                    optional=True,
                    dynamic_prompts=False,
                    placeholder="Paste the HTTPS upload URL",
                    tooltip="Enter the full HTTPS upload URL or leave blank to use the AtomForce configuration. Keep URLs with credentials private.",
                ),
                io.Int.Input(
                    "timeout",
                    default=DEFAULT_UPLOAD_TIMEOUT,
                    min=1,
                    max=MAX_UPLOAD_TIMEOUT,
                    optional=True,
                    tooltip="Connection and network I/O timeout in seconds. The platform and upload server may enforce separate limits.",
                ),
            ],
            outputs=[
                io.String.Output("video_url"),
                io.Video.Output("video", tooltip="Passes the input VIDEO to downstream nodes."),
            ],
        )

    @classmethod
    def execute(cls, video, upload_url="", timeout=DEFAULT_UPLOAD_TIMEOUT):
        if not 1 <= timeout <= MAX_UPLOAD_TIMEOUT:
            raise ValueError(f"Set timeout to a value between 1 and {MAX_UPLOAD_TIMEOUT} seconds.")
        endpoint = resolve_upload_url(upload_url)
        temp_root = Path(folder_paths.get_temp_directory()).resolve()
        temp_root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=temp_root, prefix="at-upload-") as work_dir:
            path = Path(work_dir) / "video.mp4"
            video.save_to(str(path), format=Types.VideoContainer.MP4, codec=Types.VideoCodec.H264)
            if not path.stat().st_size:
                raise RuntimeError("The video to upload is empty.")
            video_url = upload_video(path, endpoint, timeout=timeout)
        return io.NodeOutput(video_url, video)
