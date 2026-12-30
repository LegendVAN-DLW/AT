"""Save ComfyUI video output and return the uploaded video's URL."""

from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

import folder_paths
from comfy_api.latest import ComfyExtension, InputImpl, Types, io, ui

from .compress import ATVideoCompress
from .host import ATUploadToHost
from .transfer import resolve_upload_url, upload_video

DEFAULT_FILENAME_PREFIX = "video/AtomForce/AtomForce"
SAVE_DIRECTORIES = ("output", "input", "temp")


class AtomForceSaveVideoOutput(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="AtomForceSaveVideoOutput",
            display_name="AT Save Video",
            category="AT",
            description="Saves an MP4, shows its preview, and returns its upload URL.",
            is_output_node=True,
            accept_all_inputs=True,  # Accept upload_key from older API workflows.
            inputs=[
                io.Video.Input("video"),
                io.String.Input("filename_prefix", default=DEFAULT_FILENAME_PREFIX),
                io.Combo.Input(
                    "save_directory",
                    options=list(SAVE_DIRECTORIES),
                    default="output",
                    optional=True,
                    tooltip="Choose a ComfyUI directory. Files in temp may be removed automatically.",
                ),
                io.String.Input(
                    "upload_url",
                    default="",
                    optional=True,
                    dynamic_prompts=False,
                    placeholder="Paste the HTTPS upload URL",
                    tooltip="Enter the full HTTPS upload URL or leave blank to use the AtomForce configuration. Keep URLs with credentials private.",
                ),
            ],
            outputs=[
                io.String.Output("video_url"),
                io.Video.Output("video", tooltip="The saved MP4 in the selected ComfyUI directory."),
            ],
        )

    @classmethod
    def execute(
        cls, video, filename_prefix=DEFAULT_FILENAME_PREFIX, save_directory="output",
        upload_url="", upload_key="", **_unused_inputs,
    ):
        endpoint = resolve_upload_url(upload_url.strip() or upload_key)
        width, height = video.get_dimensions()
        if save_directory not in SAVE_DIRECTORIES:
            raise ValueError("Choose output, input, or temp for save_directory.")
        save_root = Path(folder_paths.get_directory_by_type(save_directory)).resolve()
        folder, prefix, counter, _, _ = folder_paths.get_save_image_path(
            filename_prefix.strip() or DEFAULT_FILENAME_PREFIX,
            str(save_root),
            width,
            height,
        )
        directory = Path(folder).resolve()
        if not directory.is_relative_to(save_root):
            raise ValueError(f"The video must be saved inside the ComfyUI {save_directory} directory.")

        filename = f"{prefix}_{counter:05}_{uuid4().hex[:12]}.mp4"
        destination = directory / filename
        with NamedTemporaryFile(dir=directory, suffix=".mp4", prefix=".atomforce-", delete=False) as handle:
            temporary = Path(handle.name)
        try:
            video.save_to(str(temporary), format=Types.VideoContainer.MP4, codec=Types.VideoCodec.H264)
            if not temporary.stat().st_size:
                raise RuntimeError("The saved video is empty.")
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)

        subfolder = directory.relative_to(save_root)
        preview_folder = "" if subfolder == Path(".") else subfolder.as_posix()
        try:
            video_url = upload_video(destination, endpoint)
        except RuntimeError as error:
            relative_path = destination.relative_to(save_root).as_posix()
            raise RuntimeError(f"{error} The video was saved to {save_directory}/{relative_path}.") from None

        preview = ui.PreviewVideo([ui.SavedResult(filename, preview_folder, io.FolderType(save_directory))])
        saved_video = InputImpl.VideoFromFile(str(destination))
        return io.NodeOutput(video_url, saved_video, ui=preview)


class AtomForceVideoExtension(ComfyExtension):
    async def get_node_list(self):
        return [AtomForceSaveVideoOutput, ATVideoCompress, ATUploadToHost]


async def comfy_entrypoint():
    return AtomForceVideoExtension()
