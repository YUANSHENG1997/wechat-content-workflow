# 安装与依赖

## 1. 安装 Skill 与检查基础环境

把整个仓库安装到 Codex 技能目录中的 wechat-content-workflow 文件夹，或保留为可定位的工作副本并明确指定 SKILL.md。脚本都从这个目录运行；需要写入本地 work/outputs。Python 3.10 或以上。

```sh
python -B -m unittest discover -s tests -v
python -B scripts/pickleball_autoloop_preflight.py --stage local
```

`local` 只验证入口可运行，不证明网络、视觉或微信账号可用。没有字幕联网依赖时可以直接导入真实 SRT/VTT/JSON。

## 2. 内置 YouTube 提取

推荐在虚拟环境中安装本仓库的字幕依赖，Windows 示例：

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install ".[youtube]"
.venv/Scripts/python -B scripts/pickleball_autoloop_preflight.py --stage transcript
.venv/Scripts/python -B scripts/pickleball_autoloop_fetch.py "https://www.youtube.com/watch?v=VIDEO_ID"
```

macOS/Linux 用 `.venv/bin/python`。安装后使用同一个解释器运行，不需要额外 backend 项目、其解释器、API 密钥或浏览器登录。网络必须能访问 YouTube，视频须提供匹配语言的字幕。无字幕时不会自动下载音频做转录；可以导入自己取得的字幕。详见 [字幕操作](transcripts.md)。

## 3. 写作与来源复核

执行 [内置成文与排版说明](editorial.md)、[生产流程](workflow.md) 和 AGENTS.md，由智能体理解真实材料、写作并实际复核。无需安装其他内容技能才能遵循这些说明。已有 youtube-article-flow、article-workflow-frame、dbs-content、dbs-ai-check、humanizer-zh 等技能可作可选增强，未调用时不能声称调用。

这里的“完整版”指素材提取实现、写作说明、彩色封面模板、排版规范、验收和草稿上传入口都在同一仓库；内容理解仍由运行 Skill 的智能体完成，不是无需模型的独立写作软件。

## 4. 彩色封面与视觉检查

安装 Node.js，然后执行：

```sh
npm install
npx playwright install chromium
python -B scripts/pickleball_autoloop_preflight.py --stage cover
```

复制 assets/templates/pickleball_editorial_v3.html 为本篇封面目录的 index.html，替换标题和真实图片，保存图片来源，再运行：

```sh
node scripts/render_pickleball_cover.cjs outputs/VIDEO_ID/cover
```

默认用 Playwright Chromium。已有浏览器可设置 BROWSER_EXECUTABLE，已有模块可设置 PLAYWRIGHT_MODULE。字体优先本地 Noto Serif SC，也可选择自己有权使用的中文字体并实测。仓库不分发字体、照片，也不自动联网下载。尺寸检查通过不代替实际查看成图。guizang-social-card-skill 和 wechat-article-formatter 可增强视觉设计，但不是必须安装的运行依赖。

## 5. 微信草稿账号与验收

```sh
python -B scripts/init_workspace.py
```

复制 .env.example 为 .env，填写自己的微信 AppID 和 AppSecret。修改 work/pickleball_autoloop/config.json 的 expected_account_masked 为 AppID 前 4 位、三个点和末 4 位组成的标识。真实配置与账号不提交；需要的微信接口权限和 IP 白名单由账号持有人在微信后台配置。

```sh
python -B scripts/pickleball_autoloop_preflight.py --stage upload
```

这只检查本地配置，不会连接微信，也不证明账号接口权限。按流程完成真实审阅、评分、冻结后，已授权才执行 guarded uploader。它使用标准库，不要求另装 wechat-draft-upload 技能。不得把得到 media_id 代替回读核验。全文流程不会自动发表或群发。

## 可选旧 API 模块

只有需要旧 CLI 或回调服务才安装 `python -m pip install ".[legacy-api]"`。这些是兼容工具，生产统一用 scripts 中带验收保护的入口。新版所需的字幕功能不依赖 legacy-api。

## 定时任务

示例中的每三天一篇、09:00 只是配置，不自动创建定时任务。调度由实际运行环境另设，环境关闭时不保证准点，不补做错过的多篇。
