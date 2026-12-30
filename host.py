"""Upload a ComfyUI VIDEO using its configured temporary directory."""

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import folder_paths
from comfy_api.latest import InputImpl, Types, io

from .transfer import DEFAULT_UPLOAD_TIMEOUT, resolve_upload_url, upload_video

MAX_UPLOAD_TIMEOUT = 9999


class ATUploadToHost(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="ATUploadToHost",
            display_name="AT Upload Video to URL",
            category="AT",
            description="Upload a VIDEO and return its URL. The source can be in memory or any readable location.",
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
                io.Combo.Input(
                    "video_output",
                    options=["original", "input"],
                    default="original",
                    optional=True,
                    tooltip="Original passes the incoming VIDEO through unchanged. Input keeps a copy of the uploaded MP4 in ComfyUI input for downstream nodes that require it. Remove retained copies when no longer needed.",
                ),
            ],
            outputs=[
                io.String.Output("video_url"),
                io.Video.Output("video", tooltip="Original VIDEO or the retained MP4 in input."),
            ],
        )

    @classmethod
    def execute(cls, video, upload_url="", timeout=DEFAULT_UPLOAD_TIMEOUT, video_output="original"):
        if not 1 <= timeout <= MAX_UPLOAD_TIMEOUT:
            raise ValueError(f"Set timeout to a value between 1 and {MAX_UPLOAD_TIMEOUT} seconds.")
        if video_output not in ("original", "input"):
            raise ValueError("Choose original or input for video_output.")
        endpoint = resolve_upload_url(upload_url)
        keep = video_output == "input"
        # Only choose a destination. Never inspect or constrain the source path.
        root = Path(folder_paths.get_input_directory() if keep else folder_paths.get_temp_directory()).resolve()
        root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=root, prefix="at-upload-") as work_dir:
            path = Path(work_dir) / (f"AT_{uuid4().hex}.mp4" if keep else "video.mp4")
            video.save_to(str(path), format=Types.VideoContainer.MP4, codec=Types.VideoCodec.H264)
            if not path.stat().st_size:
                raise RuntimeError("The video to upload is empty.")
            if keep:
                destination = root / path.name
                path.replace(destination)
                try:
                    video = InputImpl.VideoFromFile(str(destination))
                    video_url = upload_video(destination, endpoint, timeout=timeout)
                except Exception:
                    destination.unlink(missing_ok=True)
                    raise
            else:
                video_url = upload_video(path, endpoint, timeout=timeout)
        return io.NodeOutput(video_url, video)
