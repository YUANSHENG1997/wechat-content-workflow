# 内置字幕提取与导入

本版本不再依赖另一个 backend 项目。安装 `python -m pip install ".[youtube]"` 后，用仓库自带入口处理链接或 11 位视频 ID：

```sh
python -B scripts/pickleball_autoloop_fetch.py "https://www.youtube.com/watch?v=VIDEO_ID"
python -B scripts/pickleball_autoloop_fetch.py "https://youtu.be/VIDEO_ID" --languages zh-Hans zh en
```

以上 `VIDEO_ID` 替换为真实视频 ID。支持 watch、短链接、shorts、embed、live 和移动端链接；只识别 YouTube 域名，不接受播放列表或伪装域名。

## 获取顺序与语言

默认先用 youtube-transcript-api，再尝试一次 yt-dlp 备用路径。可用 `--provider api` 或 `--provider yt-dlp` 单独诊断。只取字幕，不下载音视频，不做语音识别，也不读取浏览器 Cookie。

默认语言顺序为 en、zh-Hans、zh-Hant、zh。同一语言优先人工字幕，再选自动字幕；优先语言的自动字幕先于次选语言的人工字幕。已知原视频语言时，用 `--languages` 把它放首位。没有匹配语言时停止，不悄悄使用别的语言或机器翻译字幕。

提取失败会给出两个提供方的错误类型；签名 URL、Cookie 和代理凭据不写进错误信息。无字幕、语言不匹配、地区或登录限制、网络封锁均可能导致失败，不保证任何链接都可提取。

## 本地导入，不需要联网依赖

```sh
python -B scripts/pickleball_autoloop_fetch.py VIDEO_ID --subtitle-file source.srt --language en --caption-kind manual
python -B scripts/pickleball_autoloop_fetch.py VIDEO_ID --subtitle-file source.vtt --language zh
python -B scripts/pickleball_autoloop_fetch.py VIDEO_ID --subtitle-file captured.json
```

支持 SRT、WebVTT、YouTube JSON3、`text/start/duration` 片段数组，以及本入口生成的 capture JSON。捕获 JSON 的视频 ID 必须匹配；本地文件未知语言记 und，未知人工/自动类型及原始提取时间记 null，不能猜测。capture JSON 已有的带时区提取时间在导入时保留，落盘时间另记。时间非法、乱序、空文件、解析不完整时失败，不产出假字幕。

## 两阶段操作与复用

网络阶段可以只生成捕获 JSON，再离线落盘，避免本地写入失败后重复访问 YouTube：

```sh
python -B scripts/pickleball_autoloop_fetch.py VIDEO_ID --fetch-only > captured.json
python -B scripts/pickleball_autoloop_fetch.py VIDEO_ID --subtitle-file captured.json
```

确认第一条命令退出码为 0 后再导入。Windows PowerShell 5 的重定向可能写成 UTF-16；请使用 PowerShell 7/UTF-8 重定向，或直接使用不带 `--fetch-only` 的默认落盘方式。只有用户允许复用时才复用旧材料，记录实际提取时间。

## 输出与完整性

默认目录为 `outputs/VIDEO_ID/`，可以用 `--output-dir` 指定其他目录：

- `_capture.json`：提供方返回的文本和时间结构及语言类型信息。
- `_segments.json`：保留片段文本与时间，不把规范化字幕冒充原始片段。
- `_clean_transcript.txt`、`.srt`、`.vtt`：供阅读及时间定位的规范化副本。
- `_subtitle_meta.json`：最后写入的完成标记，含来源、提取时间、语言、字幕类型及各文件 SHA256。
- 本地导入时另保存 `_original.srt/.vtt/.json`，保留输入的原始字节。

以上文件均带视频 ID 前缀。字幕文件存在时默认不覆盖；显式 `--overwrite` 也不会更改已写文章、已审阅或已有上传记录的来源，须另选目录。写入中断时不会留下新的完成标记。需要核对时调用 `wechat_copilot.transcript_artifacts.validate_transcript_bundle(folder, video_id)`。

字幕结束时间不等于视频总时长。`complete_video_duration_verified` 保持 false，只有读取连续内容、检查视频及缺失区段后才能作内容完整性判断。程序不会生成伪装成完成稿的中文模板。

长字幕可分块阅读：

```sh
python -B scripts/prepare_transcript_chunks.py outputs/VIDEO_ID/VIDEO_ID.srt --video-id VIDEO_ID --output-dir outputs/VIDEO_ID
```

分块工具不会改写原始片段文件或字幕哈希，已有分块默认不覆盖。素材整理按 [成文与排版](editorial.md) 执行。

实现依据：[youtube-transcript-api 官方 API](https://github.com/jdepoix/youtube-transcript-api#api)、[yt-dlp 官方 Python 接口](https://github.com/yt-dlp/yt-dlp#embedding-yt-dlp)。依赖通过包管理器安装，不把第三方库或私人字幕打包进仓库。
