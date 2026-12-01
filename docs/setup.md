# 安装与依赖

## 核心检查

```sh
python -B -m unittest discover -s tests -v
python -B scripts/init_workspace.py
```

复制.env.example为.env，填写自己的账号。修改work/pickleball_autoloop/config.json的expected_account_masked为AppID前4位、三个点和末4位组成的标识。实际配置不提交；账号不匹配时停止。

## 外部字幕模块

复制local_settings.json.example为local_settings.json，设置backend_root和backend_python，或者使用BACKEND_ROOT、BACKEND_PYTHON环境变量。路径只放本地配置。

字幕适配器复用外部backend的app.transcripts.fetch_transcript_document及app.workflow_artifacts.write_default_transcript_artifacts，需要该backend自己的解释器与字幕依赖；本仓库不包含其实现。没有backend时可自行准备真实SRT，再用prepare_transcript_chunks.py保存段落及分块，不能据标题编造字幕。

## 封面

安装Node.js，然后执行：

```sh
npm install
npx playwright install chromium
```

复制彩色模板为本篇封面目录的index.html，替换标题与图片，保存真实图片来源，再运行：

```sh
node scripts/render_pickleball_cover.cjs outputs/VIDEO_ID/cover
```

默认使用Playwright的Chromium。已有浏览器可设置BROWSER_EXECUTABLE；已有模块可设置PLAYWRIGHT_MODULE。字体优先使用本地Noto Serif SC，仓库不分发字体。必须检查实际字体、完整导出图和手机缩略图；更换不同宽高比照片时同步调整照片栏，不能拉伸图片或裁掉关键人物。

## 内容技能

完整生产需在实际智能体环境安装以下技能或提供等效能力：youtube-article-flow、article-workflow-frame、dbs-content、dbs-ai-check、humanizer-zh、guizang-social-card-skill、wechat-article-formatter、wechat-draft-upload。

本仓库只声明依赖，不打包上游技能目录、第三方素材或个人记录。缺少技能时核心文件检查仍能运行，但不能声称完成了技能调用或整篇内容生产。技能的版式校验器由该技能提供；仓库渲染器另检查尺寸、溢出和原图放大。

## 可选旧API模块

需要旧CLI或回调服务时另行安装：

```sh
python -m pip install -e ".[legacy-api]"
```

旧模块的直接draft/publish能力不代表当前任务有发表授权，生产仍使用带保护入口。

## 调度

示例记录每三天一篇、09:00的目标时间，不会自动创建定时任务。应在实际运行环境配置一个调度并读取流程手册。环境关闭或不可用时不保证准点，不补做错过的多篇。
