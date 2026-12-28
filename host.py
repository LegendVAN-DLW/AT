"""Upload a ComfyUI VIDEO using its configured temporary directory."""

from pathlib import Path
from tempfile import TemporaryDirectory

import folder_paths
from comfy_api.latest import Types, io

from .transfer import resolve_upload_url, upload_video


class ATUploadToHost(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="ATUploadToHost",
            display_name="AT Upload to Host",
            category="AT/Video",
            description="Uploads a VIDEO through the configured ComfyUI temp directory and returns its URL.",
            is_output_node=True,
            inputs=[
                io.Video.Input("video"),
                io.String.Input(
                    "upload_url",
                    display_name="上传地址 (upload_url)",
                    default="",
                    optional=True,
                    dynamic_prompts=False,
                    placeholder="https://… 上传接口",
                    tooltip="留空使用 AtomForce 配置。含凭证的地址只填在私有工作流。",
                ),
            ],
            outputs=[
                io.String.Output("video_url"),
                io.Video.Output("video", tooltip="Passes the input VIDEO to downstream nodes."),
            ],
        )

    @classmethod
    def execute(cls, video, upload_url=""):
        endpoint = resolve_upload_url(upload_url)
        temp_root = Path(folder_paths.get_temp_directory()).resolve()
        temp_root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=temp_root, prefix="at-upload-") as work_dir:
            path = Path(work_dir) / "video.mp4"
            video.save_to(str(path), format=Types.VideoContainer.MP4, codec=Types.VideoCodec.H264)
            if not path.stat().st_size:
                raise RuntimeError("待上传的视频为空。")
            video_url = upload_video(path, endpoint)
        return io.NodeOutput(video_url, video)
