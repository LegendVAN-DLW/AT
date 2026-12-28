"""Save ComfyUI video output and return its AtomForce staging URL."""

from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

import folder_paths
from comfy_api.latest import ComfyExtension, Types, io, ui

from .transfer import get_upload_key, upload_video
from .video_source import AtomForceInspectVideoSource


class AtomForceSaveVideoOutput(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="AtomForceSaveVideoOutput",
            display_name="AtomForce Save Video",
            category="AtomForce/video",
            description="Saves an MP4, shows its preview, and returns its AtomForce URL.",
            is_output_node=True,
            inputs=[
                io.Video.Input("video"),
                io.String.Input("filename_prefix", default="video/AtomForce"),
            ],
            outputs=[
                io.String.Output("video_url"),
                io.Video.Output("video"),
            ],
        )

    @classmethod
    def execute(cls, video, filename_prefix="video/AtomForce"):
        upload_key = get_upload_key()
        width, height = video.get_dimensions()
        output_root = Path(folder_paths.get_output_directory()).resolve()
        folder, prefix, counter, _, _ = folder_paths.get_save_image_path(
            filename_prefix.strip() or "video/AtomForce",
            str(output_root),
            width,
            height,
        )
        directory = Path(folder).resolve()
        if not directory.is_relative_to(output_root):
            raise ValueError("视频保存目录必须位于 ComfyUI 的 output 目录内。")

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

        subfolder = directory.relative_to(output_root)
        preview_folder = "" if subfolder == Path(".") else subfolder.as_posix()
        try:
            video_url = upload_video(destination, upload_key)
        except RuntimeError as error:
            relative_path = destination.relative_to(output_root).as_posix()
            raise RuntimeError(f"{error} 视频已保存到 output/{relative_path}。") from None

        preview = ui.PreviewVideo([ui.SavedResult(filename, preview_folder, io.FolderType.output)])
        return io.NodeOutput(video_url, video, ui=preview)


class AtomForceVideoExtension(ComfyExtension):
    async def get_node_list(self):
        return [AtomForceSaveVideoOutput, AtomForceInspectVideoSource]


async def comfy_entrypoint():
    return AtomForceVideoExtension()
