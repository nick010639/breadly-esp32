# ESP32 Build · AI 硬件实验台

把「我想做一个桌面番茄钟」变成一份能照着搭的 ESP32 实验。这个 Agent Skill 会先帮你选零件，再按你手里的开发板、屏幕和按键核对引脚，把三维接线、源码和自检步骤放进一个能离线打开的 HTML 文件。

**[下载 Skill](https://github.com/nick010639/esp32-build/releases/latest) · [下载离线演示](https://github.com/nick010639/esp32-build/releases/latest/download/pico-demo.html) · [查看工作流程](SKILL.md)**

## 先试一根线

下载上面的 `pico-demo.html`，用支持 WebGL 2 的桌面浏览器打开。不用安装 Python，也不用连接开发板。

1. 在「互动接线」右侧点「按钮信号」，查看 Pico 的 GP15 到按钮触点 A 的连线。
2. 左键拖动空白处旋转面包板，右键拖动平移，滚轮放大查看孔位。
3. 切到「代码」，看看程序怎样识别一次按下，避免长按时反复切换灯光。

这个随包示例使用 Raspberry Pi Pico，演示阅读接线和代码的方式。**新实验面向 ESP32 系列开发板、免焊面包板和低压模块。** 示例不含 ESP32 固件。

## 安装和使用

从 [Releases](https://github.com/nick010639/esp32-build/releases/latest) 下载 `esp32-build-版本号.zip`，解压到名为 `esp32-build` 的文件夹。把整个文件夹放进助手的技能目录。以 Codex 为例，安装后入口应为 `~/.agents/skills/esp32-build/SKILL.md`，Windows 下为 `%USERPROFILE%\.agents\skills\esp32-build\SKILL.md`。已有旧版时先备份。

也可以把仓库克隆到一个空目录，让能读写本地文件、执行命令的助手读取其中的 [SKILL.md](SKILL.md)。请把新实验保存在单独的项目文件夹。

**还没买零件时**，可以这样开口。

> 用 $esp32-build 帮我做一个 ESP32 桌面番茄钟。屏幕显示倒计时，一个按键暂停或继续。先给我采购清单，标出容易买错的规格。

**已有零件时**，附上能看清型号、针脚标注的照片，或者给出具体型号。

> 用 $esp32-build 和我上传的这套零件做番茄钟。请按实物核对引脚，生成能逐步查看接线、代码和自检步骤的离线实验页。

只有功能想法时，助手会先等你选定具体零件。生成完整 ESP32 固件项目时，需要实际编译并检查网页烧录入口。网页检查到选择串口为止。请核对目标板和写入范围后再决定是否烧录，实物效果仍需上板验证。

## 在本地生成演示

推荐 Python 3.11。在仓库根目录执行下面的命令即可生成 `dist/pico-demo.html`。若使用的是 `python3`，请相应替换命令中的 `python`。

```sh
python -B -X utf8 scripts/build_workbench.py assets/pico-button/experiment.json assets/pico-button/models.js --output dist/pico-demo.html
```

要做模型比对和浏览器检查，请在自己的 Python 环境中安装以下依赖。已有可用的 Chrome 或 Chromium 时可跳过浏览器下载。

```sh
python -m pip install Pillow playwright
python -m playwright install chromium
python -B -X utf8 scripts/doctor.py
python -B -X utf8 scripts/doctor.py --run check_workbench.py dist/pico-demo.html --view experiment --capture dist/checks
```

PDF 比对另需 Poppler 的 `pdftoppm`。编译 ESP32 固件需要 PlatformIO 或项目原生工具链。安装依赖、查阅厂商资料和首次构建可能需要联网。

## 开发与贡献

- [实物选定](references/hardware-intake.md) · [元件与模型比对](references/component-research.md) · [供电和信号](references/electrical.md)
- [项目数据与构建](references/experiment-data.md) · [三维模板](references/physical-template.md) · [实验页验收](references/workbench.md)
- 运行 `python -B -X utf8 tools/public_release.py`，按公开文件清单打包到 `dist/`。新增运行时资源时请同步更新清单，并从解压后的目录复测示例。
- 欢迎通过 [Issues](https://github.com/nick010639/esp32-build/issues) 提交最小复现步骤、板型和首条报错。分享前请检查源码、配置和内嵌源码的 HTML，移除私密照片、口令、密钥和设备标识。

## 许可

Made by Z · 原创部分采用 [MIT 许可证](LICENSE)。Three.js、ESP Web Tools 等第三方资源沿用各自许可，详见 [THIRD_PARTY.md](THIRD_PARTY.md)。
