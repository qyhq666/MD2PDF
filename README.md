# MD2PDF

把同一份 Markdown 或 Obsidian 笔记导出成适合手机竖屏阅读、平板整页阅读和 A4 打印的 PDF。可在 Linux 桌面整理资料、预览文档，也可以用命令行批量转换。

![使用虚构阅读记录演示分类和手机 PDF 预览](docs/preview.png)

- **公式与图片**　使用本地 MathJax 排版公式，支持 Obsidian 图片嵌入和相对路径。长公式尽量分行，宽表格可按行展开。
- **目录与分页**　从标题生成分层书签，保留笔记内跳转。A4 版能给已有目录补上打印页码。
- **本地资料库**　按文件夹分类，搜索、预览、导入和移动 PDF。遇到同名文件自动编号，原稿和已有 PDF 保持不变。
- **手动传书**　可将选中的 PDF 发送到同一局域网内的 Readio 书架。导出和传书分别操作。

## 快速开始

已验证环境为 Ubuntu 24.04 桌面、Python 3.12 和 Google Chrome。需要 Git、Python 的 venv 模块、中文字体和 Qt 运行库。也可使用命令名为 `chromium` 的本机浏览器。其他系统未验证。

请先让 `google-chrome` 或 `chromium` 在终端中可用。Ubuntu 上可按需安装以下系统依赖。

```bash
sudo apt install git python3.12-venv fonts-noto-cjk libxcb-cursor0 libgl1 libegl1 iproute2 libglib2.0-bin
```

在有写入权限的目录中安装。首次安装需要联网，日常转换可离线完成。

```bash
git clone https://github.com/qyhq666/MD2PDF.git
cd MD2PDF
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./run.sh
```

打开资料库后，点击「导出 Markdown」，选择 [示例笔记](examples/阅读进度.md)，再选分类和版式。也可以把笔记拖进窗口。右侧可翻页预览，点击目录跳转，右键或 `Alt+左箭头` 返回。双击文件会打开系统阅读器。

左下角 **A− / A＋** 可调整界面字号，点击中间的字号恢复自动。快捷键为 `Ctrl+-`、`Ctrl++` 和 `Ctrl+0`。界面字号不影响 PDF。

## 命令行和 Agent

在项目根目录执行以下命令，即可从同一份笔记分别生成两种版式。无需启动桌面端或手动激活虚拟环境。

```bash
./md2pdf "examples/阅读进度.md" --mode compact --category "手机版" --json
./md2pdf "examples/阅读进度.md" --mode a4 --category "A4版" --json
./md2pdf --help
```

| 参数 | 作用 |
| --- | --- |
| `--mode compact` | 默认手机紧凑版，100 × 190 mm，11 磅正文 |
| `--mode comfortable` | 手机舒适版，100 × 190 mm，12.5 磅正文 |
| `--mode a4` | 平板与打印版，210 × 297 mm，11.5 磅正文 |
| `--category 分类` | 在项目的 `PDF/` 下创建分类，可写多级目录。省略时直接存到 `PDF/` |
| `--out 目录` | 自定义输出位置，与 `--category` 二选一。资料库外的文件不显示在应用中 |
| `--json` | 标准输出返回结构化结果，适合脚本和 Agent |

可一次传入多个文件。路径相对于调用命令时的工作目录，含空格时请加引号。退出码 `0` 表示全部成功，`1` 表示至少一个文件失败，`2` 表示参数或输出位置有误。

处理 JSON 时先读顶层 `ok`，再按输入顺序检查 `results` 中每项的 `ok`、`warnings` 和 `error`。成功时以 `output` 为准，避免同名编号后找错文件。可核对 `pages`、`images`、`math`、`bookmarks` 和 `internal_links`。一条链接换行时可能产生多个点击区域，因此 `links` 可能更大。排版诊断还包括 `wrapped_math`、`stacked_tables` 和 `min_table_pt`。

## 写笔记时

- **标题与跳转**　用 `#` 写总标题，`##` 写章节，`###` 写值得独立查阅的主题。短步骤用加粗。可写 `[[#完整标题]]`、`[[#完整标题|简称]]` 或 `[简称](#完整标题)`。也支持标题前独占一行的空定位标签 `<a id="part-a"></a>`，配合 `[简称](#part-a)` 使用。
- **插图**　建议把图片放在笔记旁的 `img/` 中，如 `![进度](img/progress.svg)` 或 `![[img/progress.svg]]`。先查相对路径、Obsidian 附件配置和常用图片目录，再按唯一文件名查找。范围限于当前 Obsidian 库或笔记所在目录及其子目录。缺图会给出提示。
- **公式**　行内用 `$x^2$`，独立公式的两个 `$$` 各占一行。多行推导可用 `aligned`。表格中只放短公式，长式移到正文。普通表格跨页时重复表头。
- **兼容范围**　不执行 Obsidian 插件、任意 HTML 或 Mermaid 脚本。不会下载远程图片，也不会把本机其他 PDF 嵌入成附件。

### A4 分章和纸质目录

左右各留 15 mm，上方留 14 mm，正文下方预留 16 mm。独立插图最大宽度为正文的 88%。页脚距底边约 8 mm，显示章节和页码。

需要独立打印的大章可在 `##` 标题前单独写一行 `---`，上下各空一行。其他小节自然续排。手机版保留普通分隔线。

在正文前或「目录」小节中放目录表，每行首格用一个文内链接指向不同的二级标题，至少两行。A4 版会补上各章的实际页码范围。也可像示例笔记一样，用至少两项的纯链接列表，每项一个文内链接，自动标注起始页。短笔记可直接使用书签。

## 可选的 Readio 传书

1. 电脑和手机连接同一 Wi-Fi，或电脑连接手机热点。在手机上打开 Readio 的「WiFi 传书」，保持页面开启。
2. 在资料库中选中一份或多份 PDF，点击「传到手机」。输入手机显示的 IPv4 地址和端口，也可从最近 8 个成功地址中选择。
3. 核对接收设备后点击「发送」。成功后回到手机书架阅读。关闭手机传书页即可停止接收。

传书使用未加密的 HTTP，只在可信局域网内使用。应用会检查地址是否在当前私有子网内，并核对接收页面。手机端协议变更、网络隔离或热点地址变化都可能导致失败。不会后台同步，电脑和手机分别管理文件。重复发送可能产生重复副本。

## 数据、更新与卸载

- 导出在本机完成。命令行不传书。桌面端仅在手动发送时联系接收设备。第三方阅读器如何处理收到的文件由其自身设置决定。
- `PDF/` 保存资料和分类，`.state/settings.json` 保存最近使用的目录、版式、字号和传书地址等本机信息。它们已加入 Git 忽略规则。分享日志前也请检查路径与文件名。
- 更新前退出应用并备份 `PDF/` 和 `.state/`。在无本地冲突的项目目录中执行 `git pull --ff-only`，然后重新运行 `.venv/bin/python -m pip install -r requirements.txt`。
- 卸载前将要保留的笔记、PDF 和设置移到项目目录之外，再删除安装目录。没有常驻同步服务。恢复时可将备份放回相同位置。

## 常见问题

| 现象 | 检查方法 |
| --- | --- |
| 浏览器启动失败 | 确认系统 Chrome 或 Chromium 可用。若没有系统浏览器，也可在虚拟环境中运行 `.venv/bin/python -m playwright install chromium` |
| 中文显示方框 | 安装 Noto Sans CJK SC 字体，重启应用并重新导出 |
| 图片缺失或同名 | 检查文件名大小写和实际位置，改用明确的相对路径 |
| 手机收不到 | 保持传书页开启，核对当前地址和端口，检查客户端隔离或防火墙 |
| 左侧找不到导出文件 | 检查所选分类和命令返回的 `output`，使用 `--out` 时可能保存在资料库外 |

## 开发与测试

```bash
.venv/bin/python -B -m unittest discover -s tests -v
```

桌面测试使用临时资料库，传书测试只连接本机模拟服务。运行测试需要允许本机回环连接和浏览器子进程。依赖版本见 [requirements.txt](requirements.txt)。

## 第三方资源

[本地公式渲染脚本](assets/es5/tex-svg-full.js) 来自 [MathJax 3.2.2](https://www.npmjs.com/package/mathjax/v/3.2.2)，原样保留，适用 [Apache License 2.0](assets/LICENSE)。该许可仅对应随附的第三方资源。Python 依赖通过 pip 单独安装，使用和再分发时请分别核对其许可，尤其是 PyMuPDF 和 PySide6。项目自身尚未指定许可证。
