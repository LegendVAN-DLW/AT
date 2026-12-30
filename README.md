# AT Video Tools

安装后在 ComfyUI 节点菜单的 **AT** 分类下找到三个节点。平台如有自定义分类，也可以按下表的完整节点名搜索。

| 节点 | 节点 ID | 用途 |
| --- | --- | --- |
| AT Save Video | `AtomForceSaveVideoOutput` | 保存 MP4，上传并返回链接和保存后的视频 |
| AT Upload Video to URL | `ATUploadToHost` | 上传视频，返回链接和原始视频或 input 副本 |
| AT Video Compress | `ATVideoCompress` | 按目标大小压缩视频 |

常用接法为 `Create Video → AT Save Video`，把 `video_url` 接到文本预览节点即可查看回传链接。需要上传原始视频时，可以从同一个上游 `VIDEO` 接到备用的 AT Upload Video to URL。两路都启用会上传两次。

需要控制文件大小时，把上游 `VIDEO` 接到 **AT Video Compress**，再把它的 `video` 输出接到 **AT Save Video**。不需要压缩时，仍可直接使用保存节点。

## AT Video Compress

节点 ID 为 `ATVideoCompress`。只做本地处理，无需上传密钥。

- `target_mb` 设置文件大小上限，默认 48 MB，1 MB 按 1,000,000 字节计算。
- `video` 输出 H.264 MP4 对应的 VIDEO，`size_mb` 输出实际文件大小，可连接文本预览。
- 先用 ComfyUI 将输入写成 MP4。如果已经符合上限，跳过额外压缩。否则保留音轨、分辨率和帧时间，降低视频码率并检查成品大小。目标越小，画质损失通常越明显。上限太低时会提示提高目标大小或缩短视频。
- 成品放在 ComfyUI 的 `temp/video/ATCompress/` 供后续节点读取，中间文件在完成后清理。要保留成品，请连接保存节点。后续节点重新封装或转码可能改变文件大小，请留出余量。

## AT Save Video

独立自定义节点 **AT Save Video**（节点 ID 为 `AtomForceSaveVideoOutput`）。接入 VIDEO 后，节点把 MP4 保存到所选的 ComfyUI 目录，显示本地预览，并将成品发送到配置的上传接口。

- `video_url` 输出上传接口返回的视频地址。
- `video` 输出刚保存并上传的 MP4，后续节点可直接读取这个文件。
- **保存目录**（`save_directory`）可选 `output`、`input`、`temp`。默认选 `output`，旧工作流省略此项时也使用 `output`。
- `filename_prefix` 决定所选目录下的子目录和文件名前缀，默认是 `video/AtomForce/AtomForce`。例如选 `input` 时，成品位于 `input/video/AtomForce/`。

节点在所选目录内先写临时文件，完成后改名为成品，再读取并上传成品。`temp` 由 ComfyUI 指定，可能与系统临时目录不同。ComfyUI 或平台可能清理这里的文件，长期保留请另存副本。平台需允许对所选目录读写。选择目录不会修改水印设置。

## AT Upload Video to URL

将 Create Video、超分节点或加载视频节点的 `VIDEO` 直接接到此节点。本节点不检查源文件是否在 input、output 或 temp 里，支持内存视频和运行环境可读取的视频。保留原 ID ATUploadToHost。

- video_output 选 original（默认）时，临时 MP4 放在 temp，上传后清理，右侧 video 原样传递上游 VIDEO。
- 如果下游要求文件在 input，选 input。节点将本次上传的 MP4 保存在 input 根目录，右侧 video 指向这份文件。成功后需自行清理副本，失败时会清除本次副本。源文件不会被移动。
- 两种模式都只上传一次，右侧 video_url 为接口返回的链接。平台仍需允许读写相应文件和访问上传接口。

`timeout` 控制连接和网络读写的等待时间，默认 360 秒。RunningHub 或接收接口可能有各自的时限。

如需保留一份文件并选择保存目录，请使用 AT Save Video。如接收接口有大小限制，可在上传前接入 AT Video Compress。

## 安装与配置

将仓库放在 ComfyUI 的 `custom_nodes/AT` 目录后重启 ComfyUI。更新时替换原来的 AT 插件代码，保留自己的本地密钥配置，避免安装两份同名节点。插件使用 ComfyUI V3 自定义节点 API，压缩功能使用 ComfyUI 视频环境中的 PyAV 和 libx264 编码器。

在 AT Save Video 或 AT Upload Video to URL 的 `upload_url` 中粘贴完整的 HTTPS 上传地址。使用 AtomForce 时，保留地址里的 `?uploadKey=` 和它的值。节点会按填写的地址和查询参数上传。

控件沿用英文参数名。已有工作流可以继续使用原节点 ID。排查重名时请核对上表的节点 ID 和输出端口，画布上的自定义标题可能与注册名不同。两个上传节点都输出 `video_url` 和 `video`。

其他公网 HTTPS 接口需要接受 `POST multipart/form-data`，视频文件字段名为 `file`，并以 JSON 返回视频链接，例如 `{"video_url":"https://example.com/video.mp4"}` 或 `{"data":{"url":"https://example.com/video.mp4"}}`。

如果 Windows 上的代理把默认 AtomForce 上传域名解析为 `198.18.0.0/15` 范围内的虚拟地址，两个上传节点会尝试使用系统为 HTTPS 配置的本机 HTTP 代理。仅默认接口的 443 端口支持此方式，代理必须监听在 `127.0.0.1` 或 `::1`，并且该域名未配置为跳过代理。节点仍验证 AtomForce 的 HTTPS 证书。其他上传地址继续要求解析到公网 IP。切换视频保存目录不会改变网络连接方式。

上传地址留空时，节点依次读取运行环境变量 `ATOMFORCE_VIDEO_UPLOAD_KEY` 和插件目录里的 `atomforce-upload-key.local` 文件，使用默认 AtomForce 接口。旧工作流中的 `upload_key` 也可继续使用。

手填内容可能以明文保存在工作流、运行记录或导出的 JSON 中。请只在私有工作流里填写，分享前清空并检查导出内容。在 RunningHub 上使用时，需确认平台允许访问 AtomForce。不要将个人密钥写入共享插件。

拖入节点，将上游 VIDEO 接到 `video` 插座，下游接收 VIDEO 时连接 `video`，需要地址时连接 `video_url`。

未配置密钥时，节点会在保存前报错。如果视频已保存但回传失败，错误信息会包含所选目录和成品相对路径。
