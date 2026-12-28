"""Report the source offered by a VIDEO object and pass it through unchanged."""

import io as streams
import json
import logging
import os
from pathlib import Path
from urllib.parse import urlsplit

import folder_paths
from comfy_api.latest import Input, io

log = logging.getLogger(__name__)


def _file_source(source):
    report = {"source_kind": "file_path", "source_path": source}
    try:
        resolved = Path(source).resolve()
        roots = {
            "input": Path(folder_paths.get_input_directory()).resolve(),
            "output": Path(folder_paths.get_output_directory()).resolve(),
            "temp": Path(folder_paths.get_temp_directory()).resolve(),
        }
    except (OSError, RuntimeError, ValueError):
        report["directory"] = "unresolved"
        return report

    report["resolved_path"] = str(resolved)
    for name in sorted(roots, key=lambda name: len(roots[name].parts), reverse=True):
        if resolved.is_relative_to(roots[name]):
            report["directory"] = name
            break
    else:
        report["directory"] = "other"
    return report


def _describe_source(video):
    getter = getattr(video, "get_stream_source", None)
    if not callable(getter):
        return {"source_kind": "unavailable"}
    if getattr(getter, "__func__", None) is Input.Video.get_stream_source:
        # ComfyUI's default implementation encodes a new video into memory.
        return {"source_kind": "in_memory_video"}

    try:
        source = getter()
    except Exception as error:
        return {"source_kind": "read_error", "error_type": type(error).__name__}

    if isinstance(source, streams.BytesIO):
        return {"source_kind": "memory_stream"}
    if isinstance(source, os.PathLike):
        source = os.fspath(source)
    if not isinstance(source, str) or not source:
        return {"source_kind": "unavailable"}

    if source.lower().startswith(("http://", "https://")):
        try:
            address = urlsplit(source)
        except ValueError:
            return {"source_kind": "invalid_url"}
        return {"source_kind": "remote_url", "host": address.hostname}

    return _file_source(source)


class AtomForceInspectVideoSource(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="AtomForceInspectVideoSource",
            display_name="检查视频来源 (AtomForce)",
            category="AtomForce/video",
            description="报告上游 VIDEO 提供的来源，供上传前诊断。",
            inputs=[
                io.Video.Input("video"),
                io.String.Input("label", default=""),
            ],
            outputs=[
                io.Video.Output("video"),
                io.String.Output("source_info"),
            ],
        )

    @classmethod
    def execute(cls, video, label=""):
        report = {"label": label, "video_type": type(video).__name__, **_describe_source(video)}
        text = json.dumps(report, ensure_ascii=False)
        log.warning("AtomForce VIDEO 来源 %s", text)
        return io.NodeOutput(video, text, ui={"text": [text]})
