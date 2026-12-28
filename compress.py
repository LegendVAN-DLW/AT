"""Create a size-limited local MP4 for a downstream ComfyUI VIDEO input."""

import math
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import folder_paths
from comfy_api.latest import InputImpl, Types, io

MB = 1_000_000


def _encode(source, target, bitrate):
    # Use the PyAV library already used by ComfyUI. Keep decoded frames off the GPU.
    import av

    with av.open(str(source)) as src, av.open(str(target), mode="w") as dst:
        video = src.streams.video[0]
        stream = dst.add_stream("libx264", rate=video.average_rate or video.guessed_rate or 24)
        stream.width, stream.height = video.width, video.height
        stream.pix_fmt = "yuv420p"
        stream.bit_rate = bitrate
        stream.codec_context.time_base = video.time_base
        stream.options = {"preset": "veryfast"}
        # Preserve the original audio packets, including timestamps.
        audio = {s.index: dst.add_stream_from_template(s) for s in src.streams.audio}
        frames = 0
        for packet in src.demux(video, *src.streams.audio):
            if packet.stream.index in audio:
                if packet.dts is not None:
                    packet.stream = audio[packet.stream.index]
                    dst.mux(packet)
                continue
            for frame in packet.decode():
                frame.pict_type = 0
                dst.mux(stream.encode(frame))
                frames += 1
        if not frames:
            raise RuntimeError("AT Video Compress 没有读到可编码的视频帧。")
        dst.mux(stream.encode(None))


def _fit(source, target, limit):
    import av

    with av.open(str(source)) as src:
        video = src.streams.video[0]
        duration = float(video.duration * video.time_base) if video.duration else (src.duration or 0) / av.time_base
        audio_bytes = sum(p.size for p in src.demux(*src.streams.audio)) if src.streams.audio else 0
    if not math.isfinite(duration) or duration <= 0:
        raise RuntimeError("无法确定视频时长，请检查视频文件。")
    # Leave headroom for the MP4 container. Always retry from the original.
    budget = int(limit * 0.97) - audio_bytes
    bitrate = int(budget * 8 / duration)
    for _ in range(4):
        if bitrate < 16_000:
            break
        _encode(source, target, bitrate)
        actual = target.stat().st_size
        if 0 < actual <= limit:
            return
        if actual == 0:
            raise RuntimeError("AT Video Compress 编码结果为空。")
        bitrate = int(bitrate * 0.94 * budget / (actual - audio_bytes))
    raise RuntimeError("保持原分辨率和音轨时无法达到目标大小。请提高目标 MB 或缩短视频。")


class ATVideoCompress(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="ATVideoCompress",
            display_name="AT Video Compress",
            category="AT/Video",
            description="按大小上限压缩为 H.264 MP4，保留音轨。只在本地处理，不上传。",
            inputs=[
                io.Video.Input("video"),
                io.Int.Input(
                    "target_mb", display_name="目标大小 (MB)", default=48, min=1, max=8192,
                    tooltip="1 MB = 1,000,000 字节。MP4 未超过上限时跳过额外压缩。",
                ),
            ],
            outputs=[
                io.Video.Output("video"),
                io.Float.Output("size_mb", tooltip="成品 MP4 的实际大小，单位 MB。"),
            ],
        )

    @classmethod
    def execute(cls, video, target_mb=48):
        if not 1 <= target_mb <= 8192:
            raise ValueError("目标大小必须在 1 到 8192 MB 之间。")
        limit = int(target_mb * MB)
        root = Path(folder_paths.get_temp_directory()).resolve()
        folder = (root / "video" / "ATCompress").resolve()
        if not folder.is_relative_to(root):
            raise ValueError("压缩文件必须位于 ComfyUI 的 temp 目录内。")
        folder.mkdir(parents=True, exist_ok=True)
        # The returned VIDEO needs a stable file after intermediate files are removed.
        destination = folder / f"AT_{uuid4().hex}.mp4"
        with TemporaryDirectory(dir=folder, prefix="encode-") as work:
            source = Path(work) / "source.mp4"
            video.save_to(str(source), format=Types.VideoContainer.MP4, codec=Types.VideoCodec.H264)
            size = source.stat().st_size
            if not size:
                raise RuntimeError("输入视频为空。")
            result = source
            if size > limit:
                result = Path(work) / "compressed.mp4"
                _fit(source, result, limit)
                size = result.stat().st_size
            result.replace(destination)
        return io.NodeOutput(InputImpl.VideoFromFile(str(destination)), size / MB)
