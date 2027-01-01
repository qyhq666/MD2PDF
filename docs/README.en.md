# MD2PDF · Markdown to PDF for Obsidian notes

[简体中文](../README.md) · [Sample Markdown](../examples/阅读进度.md) · [Desktop preview](preview.png)

Export a note for reading on a phone or for printing on A4 paper. MD2PDF runs on Linux as a standalone desktop app or CLI. You can convert Markdown offline without opening Obsidian or uploading your notes.

| Phone · 100 × 190 mm | A4 · 210 × 297 mm |
| :---: | :---: |
| <img src="phone.png" width="284" alt="Phone PDF showing a chart, a table and an equation"> | <img src="a4.png" width="382" alt="The same Markdown note on a single A4 page with page references"> |

Both previews show the first page of the [sample note](../examples/阅读进度.md). The phone version has two pages. The A4 version fits on one page.

- Typeset LaTeX math locally with MathJax. Long equations can wrap and wide tables can switch to stacked rows.
- Embed local images using Markdown links or Obsidian embeds such as `![[plot.png]]`. Headings become PDF bookmarks and internal links stay clickable.
- Convert a folder recursively, preserve its subfolders and merge selected PDFs in chapter order from the desktop library.
- Keep the source files intact. If an export already exists, the converter adds a number to the new filename.

## Install on Ubuntu

Tested on Ubuntu 24.04 with Python 3.12 and Google Chrome. The desktop interface and diagnostics are in Chinese. The CLI accepts English options and returns JSON for scripts.

Install Chrome or Chromium so that `google-chrome` or `chromium` is on your PATH. The following commands install the remaining dependencies.

```bash
sudo apt install git python3.12-venv fonts-noto-cjk libxcb-cursor0 libgl1 libegl1 iproute2 libglib2.0-bin
git clone https://github.com/qyhq666/obsidian-markdown-to-pdf.git
cd obsidian-markdown-to-pdf
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

If you do not have a system browser, install the Playwright build with `.venv/bin/python -m playwright install chromium`.

## Export the sample

```bash
./md2pdf "examples/阅读进度.md" --mode compact --category phone --json
./md2pdf "examples/阅读进度.md" --mode a4 --category print --json
./md2pdf --help
```

The two files appear in `PDF/phone/` and `PDF/print/`. Read `results[].output` for the actual filename and check `warnings` for missing assets. Exit codes are `0` for success, `1` if an input failed and `2` for invalid arguments or output settings.

| Option | Behavior |
| --- | --- |
| `--mode compact` | Phone layout with 11 pt text, the default |
| `--mode comfortable` | Phone layout with 12.5 pt text |
| `--mode a4` | A4 layout with 11.5 pt text and print margins |
| `--category NAME` | Store the result under `PDF/` in the desktop library |
| `--out DIR` | Write to a custom directory instead of using `--category` |
| `--flat` | Put all PDFs from a recursive export in one directory |
| `--image-dir DIR` | Search one additional image directory for this run |

Pass one or more files or folders. For example, `./md2pdf examples --mode a4 --category samples --json` exports the sample folder recursively. Paths are relative to your working directory.

## Desktop library

Run `./run.sh` and drag in a Markdown file or folder. Select **导出 Markdown** for files or **导出文件夹** for a folder. Select two or more PDFs with Ctrl or Shift and choose **合并 PDF** to change the order and name of the merged document. Originals are kept by default.

## Privacy and limits

- Convert trusted notes. MD2PDF resolves explicit relative paths and can read local images outside the note's own directory. It also searches Obsidian vaults and Git projects for missing images by filename. Ambiguous matches are reported.
- Remote images, arbitrary HTML, Mermaid scripts and Obsidian plugins are unsupported. Conversion works offline after setup.
- The optional **传到手机** action sends selected PDFs to Readio over unencrypted HTTP. Use a trusted local network. There is no background sync.
- Back up `PDF/` and `.state/` before updating or uninstalling. The latter stores local preferences and recent transfer addresses.

## Development and licensing

Run `.venv/bin/python -B -m unittest discover -s tests -v` with permission to start a browser and a local loopback test server. For [bug reports](https://github.com/qyhq666/obsidian-markdown-to-pdf/issues), use a minimal example without private notes or addresses.

The project has no declared license. The bundled [MathJax script](../assets/es5/tex-svg-full.js) is covered by its own [Apache 2.0 license](../assets/LICENSE). Check the licenses of the [Python dependencies](../requirements.txt) separately.
