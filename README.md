# ESP32 Build · AI 硬件实验台

把「我想做一个桌面番茄钟」变成一份能照着搭的 ESP32 实验。这个 Agent Skill 会先帮你选零件，再按你手里的开发板、屏幕和按键核对引脚，把三维接线、源码和自检步骤放进一个能离线打开的 HTML 文件。

**[下载 Skill](https://github.com/nick010639/esp32-build/releases/latest) · [下载 ESP32-S3 番茄钟演示](https://github.com/nick010639/esp32-build/releases/latest/download/esp32-s3-pomodoro.html) · [查看工作流程](SKILL.md)**

## 试一试「带我搭建」

下载 `esp32-s3-pomodoro.html`，用支持 WebGL 2 的浏览器打开。看演示不用安装 Python，也不用连接开发板。演示页独立发布，安装 Skill 时不用下载它。

1. 在「互动接线」里点「带我搭建」，先看空面包板。手机上先点「接法」。
2. 点「下一步」，依次放上 ESP32-S3 N16R8、ST7789 彩屏和三个按键。继续前进，每次只加一根跳线，面板会标出两端孔位。点「上一步」可以倒回查看。
3. 在电脑上，左键拖空白处旋转，右键拖动平移，滚轮缩放。切到「代码」，选「专注与休息」（`timer.h`），看看程序怎样在第四次专注结束后切换到长休息。

> **只看演示时无需烧录。** 页面内嵌本例的固件。原工程缺少完整的用电预算，未完成实物验证。搭建前请按手中板卡核对供电、针序和下载接口，切勿直接套用到不同版本的零件。

## 安装和使用

从 [Releases](https://github.com/nick010639/esp32-build/releases/latest) 下载 `esp32-build-版本号.zip`，解压到名为 `esp32-build` 的文件夹。把整个文件夹放进助手的技能目录。以 Codex 为例，安装后入口应为 `~/.agents/skills/esp32-build/SKILL.md`，Windows 下为 `%USERPROFILE%\.agents\skills\esp32-build\SKILL.md`。已有旧版时先备份。

也可以把仓库克隆到一个空目录，让能读写本地文件、执行命令的助手读取其中的 [SKILL.md](SKILL.md)。请把新实验保存在单独的项目文件夹。

**还没买零件时**，可以这样开口。

> 用 $esp32-build 帮我做一个 ESP32 桌面番茄钟。屏幕显示倒计时，一个按键暂停或继续。先给我采购清单，标出容易买错的规格。

**已有零件时**，附上能看清型号、针脚标注的照片，或者给出具体型号。

> 用 $esp32-build 和我上传的这套零件做番茄钟。请按实物核对引脚，生成能逐步查看接线、代码和自检步骤的离线实验页。

只有功能想法时，助手会先等你选定具体零件。生成完整 ESP32 固件项目时，需要实际编译并检查网页烧录入口。网页检查到选择串口为止。请核对目标板和写入范围后再决定是否烧录，实物效果仍需上板验证。

## 在本地生成自己的实验页

推荐 Python 3.11。在仓库根目录安装模型比对和浏览器检查所需的依赖并检查环境。已有可用的 Chrome 或 Chromium 时可跳过浏览器下载。

```sh
python -m pip install Pillow playwright
python -m playwright install chromium
python -B -X utf8 scripts/doctor.py
```

PDF 比对另需 Poppler 的 `pdftoppm`。编译 ESP32 固件需要 PlatformIO 或项目原生工具链。安装依赖、查阅厂商资料和首次构建可能需要联网。

让助手按照 [SKILL.md](SKILL.md) 核对实物、建立项目并完成模型比对。以下命令适用于已有源码和 PlatformIO 配置的完整工程。把 `YOUR_PROJECT` 换成自己的项目目录。

```sh
python -B -X utf8 scripts/doctor.py --run build_workbench.py YOUR_PROJECT/experiment.json YOUR_PROJECT/models.js --require-firmware --output YOUR_PROJECT/esp32.html
```

## 开发与贡献

- [实物选定](references/hardware-intake.md) · [元件与模型比对](references/component-research.md) · [供电和信号](references/electrical.md)
- [项目数据与构建](references/experiment-data.md) · [三维模板](references/physical-template.md) · [实验页验收](references/workbench.md)
- 运行 `python -B -X utf8 tools/public_release.py`，按公开文件清单打包到 `dist/`。新增运行时资源时请同步更新清单，并用解压后的工具复测自己的项目。
- 欢迎通过 [Issues](https://github.com/nick010639/esp32-build/issues) 提交最小复现步骤、板型和首条报错。分享前请检查源码、配置和内嵌源码的 HTML，移除私密照片、口令、密钥和设备标识。

## 许可

Made by Z · 原创部分采用 [MIT 许可证](LICENSE)。Three.js、ESP Web Tools 等第三方资源沿用各自许可，详见 [THIRD_PARTY.md](THIRD_PARTY.md)。
