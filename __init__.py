"""Save ComfyUI video output and return its AtomForce staging URL."""

from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs
from uuid import uuid4

import folder_paths
from comfy_api.latest import ComfyExtension, InputImpl, Types, io, ui

from .compress import ATVideoCompress
from .transfer import ENDPOINT, get_upload_key, upload_video

DEFAULT_FILENAME_PREFIX = "video/AtomForce/AtomForce"
SAVE_DIRECTORIES = ("output", "input", "temp")


def _resolve_upload_key(value):
    value = (value or "").strip()
    if not value:
        return get_upload_key()
    if value.startswith(ENDPOINT + "?"):
        keys = parse_qs(value.partition("?")[2], keep_blank_values=True).get("uploadKey", [])
        value = keys[0].strip() if len(keys) == 1 else ""
    if (not value or value.startswith("af_stage_read_") or "://" in value
            or any(c.isspace() or c in "?#&" for c in value)):
        raise ValueError("请填写上传密钥或完整的 AtomForce 上传地址，不能使用视频播放链接。")
    return value


class AtomForceSaveVideoOutput(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="AtomForceSaveVideoOutput",
            display_name="AT Save Video",
            category="AT/Video",
            description="Saves an MP4, shows its preview, and returns its AtomForce URL.",
            is_output_node=True,
            inputs=[
                io.Video.Input("video"),
                io.String.Input("filename_prefix", default=DEFAULT_FILENAME_PREFIX),
                io.Combo.Input(
                    "save_directory",
                    display_name="保存目录",
                    options=list(SAVE_DIRECTORIES),
                    default="output",
                    optional=True,
                    tooltip="选择 ComfyUI 的保存目录。temp 里的文件可能被清理。",
                ),
                io.String.Input(
                    "upload_key",
                    display_name="上传密钥 (upload_key)",
                    default="",
                    optional=True,
                    dynamic_prompts=False,
                    placeholder="上传密钥或完整 AtomForce 上传地址",
                    tooltip="留空使用运行环境配置。手填值可能保存在工作流和历史记录中，请勿公开分享。",
                ),
            ],
            outputs=[
                io.String.Output("video_url"),
                io.Video.Output("video", tooltip="The saved MP4 in the selected ComfyUI directory."),
            ],
        )

    @classmethod
    def execute(cls, video, filename_prefix=DEFAULT_FILENAME_PREFIX, save_directory="output", upload_key=""):
        upload_key = _resolve_upload_key(upload_key)
        width, height = video.get_dimensions()
        if save_directory not in SAVE_DIRECTORIES:
            raise ValueError("保存目录只能选择 output、input 或 temp。")
        save_root = Path(folder_paths.get_directory_by_type(save_directory)).resolve()
        folder, prefix, counter, _, _ = folder_paths.get_save_image_path(
            filename_prefix.strip() or DEFAULT_FILENAME_PREFIX,
            str(save_root),
            width,
            height,
        )
        directory = Path(folder).resolve()
        if not directory.is_relative_to(save_root):
            raise ValueError(f"视频保存目录必须位于 ComfyUI 的 {save_directory} 目录内。")

        filename = f"{prefix}_{counter:05}_{uuid4().hex[:12]}.mp4"
        destination = directory / filename
        with NamedTemporaryFile(dir=directory, suffix=".mp4", prefix=".atomforce-", delete=False) as handle:
            temporary = Path(handle.name)
        try:
            video.save_to(str(temporary), format=Types.VideoContainer.MP4, codec=Types.VideoCodec.H264)
            if not temporary.stat().st_size:
                raise RuntimeError("保存的视频为空。")
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)

        subfolder = directory.relative_to(save_root)
        preview_folder = "" if subfolder == Path(".") else subfolder.as_posix()
        try:
            video_url = upload_video(destination, upload_key)
        except RuntimeError as error:
            relative_path = destination.relative_to(save_root).as_posix()
            raise RuntimeError(f"{error} 视频已保存到 {save_directory}/{relative_path}。") from None

        preview = ui.PreviewVideo([ui.SavedResult(filename, preview_folder, io.FolderType(save_directory))])
        saved_video = InputImpl.VideoFromFile(str(destination))
        return io.NodeOutput(video_url, saved_video, ui=preview)


class AtomForceVideoExtension(ComfyExtension):
    async def get_node_list(self):
        return [AtomForceSaveVideoOutput, ATVideoCompress]


async def comfy_entrypoint():
    return AtomForceVideoExtension()
