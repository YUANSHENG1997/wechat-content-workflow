# 微信公众号内容工作流

**v0.3.0 完整版**：一个面向 Codex 的中文公众号内容生产 Skill，内置 YouTube 字幕提取、本地字幕导入、写作与审阅说明，配套模块化脚本和自然彩色封面模板。适合将真实字幕、访谈笔记或已有素材整理成可独立阅读的公众号文章，也支持续作、审阅和经授权的草稿上传。

**真实素材 → 结构改写 → 来源与阅读质检 → 彩色封面 → 排版与评分 → 草稿上传及回读**

本仓库保存代码、流程与模板。内容理解和实际审阅由运行此流程的智能体及审阅者承担；它不是安装后自主写作的独立后台程序。上传目标是微信公众号草稿箱，不默认正式发表或群发。

## 能做什么

- 接收 YouTube 链接或视频 ID，提取原始字幕及时间轴；也支持真实 SRT/VTT/JSON。
- 把讲者素材改成作者向读者直接讲解的正文，同时保留原意与内部溯源。
- 分开检查来源准确性、阅读效果、作者口吻和发布文件的一致性。
- 制作自然彩色封面，保留比赛照片的真实内容并检查手机缩略图。
- 用审阅记录、评分和文件哈希绑定终稿，拦截旧审阅、错封面及重复创建草稿。
- 按需执行某个阶段；已有任务优先恢复，不用从字幕提取全部重跑。

匹克球内容有专门的选图和教学复核约定；其他主题沿用通用写作与验收流程。

## 安装和使用

技能入口为仓库根目录的 [SKILL.md](SKILL.md)。可将整个仓库克隆到本机 Codex 技能目录下的 `wechat-content-workflow` 文件夹，也可让 Codex 的 `$skill-installer` 从本仓库根目录安装，并将技能名设为 `wechat-content-workflow`。技能在安装后的下一轮对话可用。

调用示例：

```text
用 $wechat-content-workflow，把这份真实字幕改写成公众号正文，先交正文。

用 $wechat-content-workflow，检查这篇文章的来源和作者口吻。

用 $wechat-content-workflow，为已确认的文章制作自然彩色封面和排版预览。

用 $wechat-content-workflow，验收这篇已确认的文章，通过后上传到草稿箱并回读核验。
```

字幕实现和成文说明已包含，不再依赖另一个 backend 项目，也不要求安装其他内容技能。联网提取需安装 Python 字幕依赖，封面需浏览器组件，上传需配置自己的微信账号；详见 [安装与依赖](docs/setup.md)。安装 Skill 不会自动创建定时任务。

YouTube 快速开始：

```sh
python -m pip install ".[youtube]"
python -B scripts/pickleball_autoloop_fetch.py "https://www.youtube.com/watch?v=VIDEO_ID"
```

把 VIDEO_ID 替换为真实 ID。语言、备用路径、本地导入和失败处理见 [字幕操作](docs/transcripts.md)；无字幕或受限视频不保证可提取。

## 模块

| 模块 | 入口 |
| --- | --- |
| 进度、运行锁、恢复及同日完成拦截 | scripts/pickleball_autoloop_state.py |
| 内置 YouTube 提取与 SRT/VTT/JSON 导入 | scripts/pickleball_autoloop_fetch.py |
| 提供方、解析与字幕溯源 | src/wechat_copilot/transcripts.py、transcript_artifacts.py |
| 内置成文、编辑与排版 | docs/editorial.md |
| 本地SRT切分 | scripts/prepare_transcript_chunks.py |
| 审阅、评分及文件版本绑定 | src/wechat_copilot/publishing.py |
| 只读检查与显式冻结 | scripts/pickleball_package_check.py |
| 草稿上传与实际回读 | scripts/pickleball_autoloop_upload.py |
| 标准库传输 | src/wechat_copilot/draft_transport.py |
| 彩色封面模板和渲染 | assets/templates/pickleball_editorial_v3.html、scripts/render_pickleball_cover.cjs |

## 检查与初始化

Python 3.10或更高版本。核心上传、验收及离线回归只使用标准库。

```sh
python -B -m unittest discover -s tests -v
python -B scripts/init_workspace.py
```

回归测试使用独立模拟文件及假接口，不需要真实账号、文章、比赛照片或外部项目；默认测试不访问网络。初始化只建立空本地配置，保留已有文件。

运行配置见[安装与依赖](docs/setup.md)，生产顺序见[流程手册](docs/workflow.md)，另见[彩色封面](docs/cover-style.md)和[评分规则](docs/scoring.md)。

本版本的安装、42 项回归与真实字幕测试结果见[交付质检](docs/quality-report.md)。

## 验收保护

- 必需质检项必须完整且为布尔true，不能靠一个无关的true放行。
- 新稿必须有v2验收清单、真实审阅和匹配当前文件版本的评分。
- 审阅绑定正文、发布稿、HTML、实际封面及QA；改稿后旧结论失效。
- 实际上传封面与审核路径一致，并使用校验时保存的同一份字节。
- 同日成功后不启动新一篇，未完成任务优先恢复。
- 已有ID或创建结果不明时不重复创建，创建请求不自动重试。
- 成功以回读标题、摘要、正文和封面一致为准。

程序检查不证明内容理解正确，也不代替来源复核或视觉检查。

## 仓库边界

不收录密钥、令牌、真实运行状态、草稿ID、私人文章、原始字幕、流量数据和比赛照片。.env、local_settings.json、work、outputs均默认忽略提交。模板不附第三方照片或字体。

外部内容技能为可选增强；模型、网络、Python/浏览器依赖、微信权限和调度由实际环境提供。旧API CLI是可选兼容模块，生产流程统一使用带保护的scripts入口。
