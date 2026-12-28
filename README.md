# ComfyUI AtomForce Video Output

独立自定义节点 **AtomForce Save Video**（节点 ID 为 `AtomForceSaveVideoOutput`）。接入 VIDEO 后，节点把 MP4 保存到 ComfyUI 的 `output` 目录，显示本地预览，并将视频发送到内置的 AtomForce staging 接口。

- `video_url` 输出 AtomForce 接口返回的地址。
- `video` 输出输入的视频，供后续节点继续使用。
- `filename_prefix` 决定 ComfyUI 输出目录下的子目录和文件名前缀，默认是 `video/AtomForce`。

## 安装与配置

将仓库放入 ComfyUI 的 `custom_nodes` 目录。此节点使用 ComfyUI V3 自定义节点 API，无额外 Python 依赖。

启动 ComfyUI 前，给运行 ComfyUI 的进程设置 `ATOMFORCE_VIDEO_UPLOAD_KEY`。也可以在插件目录的 `atomforce-upload-key.local` 中单独存放密钥。运行环境变量优先。仓库和工作流只需要节点代码与接口基址。

在 RunningHub 部署时，需要在该运行环境中配置密钥，并验证工作节点能访问 AtomForce。拖入节点，将上游 VIDEO 接到 `video` 插座，再将 `video_url` 接到需要地址的节点。

如果上传失败，节点会显示具体错误和已保存视频的相对路径。保存完成的视频也可在 `output` 目录中找到。

## 检查上传前的视频来源

将 **检查视频来源 (AtomForce)** 插在原来的 VIDEO 连线上。把它的 `video` 输出接回原上传节点，将 `source_info` 接到文本预览。用 `label` 标记「普通视频」或「星光超分」，方便在运行日志里对照。

本地路径会报告原值、解析后的路径和目录分类。内存视频或远程 URL 会显示来源类型，URL 只显示主机名。节点传回同一个 VIDEO 对象，供原上传节点沿用。

这是上传前的记录。如果上传插件随后复制、下载或重新封装了视频，插件内部最终打开的 `file_path` 需要由该插件自己的执行日志提供。
