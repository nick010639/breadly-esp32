# 为新实验整理数据

从[ESP32 选件与接线示例](electrical.md)开始，准备本次已确认的零件、供电、端子、引脚常量、操作步骤和每条自检的 ifFailed。以下旧版 Pico 资料仅保留为模板回归。

## 从 PlatformIO 工程直接生成烧录页

把本次设备源码、头文件及 platformio.ini 列入 files，给实际开发板的资料记录写入 chip、flashBytes。实物是双 USB 板时，在清单顶层用 firmwareBuild.usb 写明照片和资料确认的下载口。助手按现有资料填写这些字段。下面的环境名及端口仅为该款板卡的例子。

```json
{"firmwareBuild":{"part":"mcu","environment":"yd-esp32s3-n16r8","usb":"CH343P 对应的 COM USB-C"}}
```

```sh
python -B scripts/build_workbench.py PROJECT/experiment.json PROJECT/models.js --require-firmware --output PROJECT/Workbench.html
```

生成器用本次环境在独立目录编译，再读取同一次构建导出的启动镜像、分区表、应用及真实偏移。它保存页面源码摘要、工程输入摘要、环境名和原项目清单摘要，再离线打开最终 HTML 检查烧录按钮和串口选择。全部通过后才替换目标 HTML。

已有原生工程可在 `firmwareBuild.nativeSource` 填项目内独立的固件源码目录，依赖和配置随源码保存。根据本工程的烧录布局在 `flash.images` 填输出文件的相对路径和写入地址，其他目标字段见下文。输出放在源码目录外。在生成命令最后追加 `--native-build` 及原生构建程序和参数（例如在项目根目录执行的 `idf.py -C firmware -B build build`）。使用能实际重新产生全部镜像的完整构建，必要时指定新的构建输出目录。工具在运行前后比较输入，核验实际产生的每个文件，再把它们复制到独立发布目录。命令用于编译，实物写入由烧录页处理。

制作端使用 Python、PlatformIO、Playwright、Pillow 和支持 Web Serial 的 Chromium 浏览器。可用 `--platformio`、`--environment` 或 `--browser` 指定已有的程序，多个 platformio.ini 用 firmwareBuild.config 选取。PlatformIO 的公共包缓存不可写时，生成器切换到项目内的缓存重试。Windows 本机工具链无法启动时，它会检查已有且正在运行、装有 PlatformIO 的 WSL 环境，按同一项目和板型重试。

缺库就补齐具体依赖，源码报错就按首条相关诊断修正，工具链启动失败就切换到能编译同一目标的环境。网页验收失败时运行终端给出的 `--from-release` 命令。它回到发布记录所指的当前工程，再由编译器解析实际依赖、构建并重新验收。已核对的实物和此前成功的发布文件可以保留。确需用户处理时，给一个修正动作和实际续跑命令。实物结果按真实写入和回读记录。

仅当用户明确索取接线预览，在该预览的项目清单写 `"delivery":"wiring-preview"`，同时使用生成和验收的 `--wiring-preview`；文件名标明 Wiring-Preview。恢复完整交付时使用常规生成命令。

用 view 说明交付类型。experiment 表示功能实验或接线装配，model 表示仅看零件与外观，hardware 表示独立采购清单。单个零件且没有接线、源码、运行与检查时会自动采用 model。带程序的一块开发板仍可做完整功能实验。顶栏用 title，长名称可另设 shortTitle。运行资料用 run.kind 标明 firmware、script、host 或 circuit，决定合适的栏目名称。有运行步骤或实际检查才生成状态入口，有真实文件才生成代码入口。model 只需提供 title、parts 和零件的实际尺寸依据。

这是新项目可直接使用的起点。已有接线表或工程配置时也可写一个小适配器，避免维护两套引脚表。

## 准备

先按[实物选定记录](hardware-intake.md)确认方案中的关键件都由用户实际选用，再登记接线用到的端子并生成。已有工程继续使用匹配的记录。

把 `assets/pico-button/` 作为一个已填好的数据格式示例。为新项目单独建立目录，用实际部件、接线、代码、运行方式和验收动作替换示例。脚本使用 Python 3.8 或以上版本的标准库。

| 字段 | 内容与约定 |
| --- | --- |
| `title`、`goal` | 实验名和一个能观察的行为 |
| `parts` | 元件列表。每项有唯一的 `id`、可识别的 `name` 和可用端子名 `pins`。独立组件填写本次图片对应的工作尺寸和资料出处，可注明外观近似，板载器件写明所属板 |
| `wires` | 每项有唯一的 `id`、简短的 `name`、`from`、`to`。端点是 `[元件ID, 端子名]`。已核对的设计标 `confirmed`；当前连接证据不足时仅暂缓该连接。本次实物成品的所有接线均应已核对 |
| `files` | 每项有项目内的 `path` 和初学者能懂的 `role`。可附 `related` 列出相关文件，`stops` 列出讲解点。讲解点包含唯一的单行原文片段 `find` 和简短的 `note`，可用 `wire` 关联线号。无程序时可留空列表 |
| `run`、`checks` | 写实际运行方式或实物操作。每条检查列出动作 `action` 与预期 `expect`。实测结果及证据另记 |

端口统一使用稳定标识。多个器件共用总线时可以重复使用端点；对已确认使用 I²C 的元件，在项目中填写下述总线记录；SPI 器件记录各自的片选。上拉、速率和供电能力须用实物资料对照驱动配置。面包板插孔占用也需要按几何与内部导通分区另外验证。

为按型号建模的元件补上 [modelEvidence 资料记录](component-research.md)。构建时检查来源和已核实端子的声明，来源随项目数据保留。旧项目重新生成时补齐实物尺寸与来源。

## 外接 SPI 彩屏

适用于面包板、杜邦线连接的 SPI 彩屏首次调试、换屏或黑屏。已有同款同接法的稳定配置时优先沿用。型号和针序足以选驱动时，不要求用户先提供最高可用频率。

1. **先核对供电和接口。** 按模块资料区分逻辑电源、背光、地线和信号，核对正反面针序、SPI 模式与片选。断电改线，尽量缩短时钟和数据线。背光亮只能说明背光通电。禁止用升高供电电压试黑屏，尤其不能把 5 V 接到共用的 3.3 V 轨。已发生过压时先断电排查。
2. **从第一条指令开始用保守设置。** 按屏幕资料选择时钟，给上电、硬件复位和退出休眠留足等待时间。自检和应用共用一份引脚、时钟、复位、片选与初始化代码。可在申请大块画面内存前用行缓冲发色条，再画正式首屏。串口分别记录发送、内存和应用状态。自检可按需启用，不要求另刷一次。
3. **按实际看到的画面排查。** 先问“液晶屏本身显示过色块或文字吗？”若仅有背光，检查供电、共地、排针接触、时钟、数据、复位、数据/命令和片选。若自检能显示、应用黑屏，先比对两者的实际时钟和初始化，再查内存分配、像素格式、写入窗口与传输分块。烧录校验、板载灯和串口发送日志都不能证明液晶屏已显示。
4. **保留已验证的设置。** 在项目中记录屏型、接法、供电、SPI 参数、复位等待、可恢复固件和用户看到的结果。需要更快时优先减少重复像素传输，再在规格内逐档提速。保持其余条件不变，逐次检查冷启动、首屏和持续刷新。异常就回退。多项一起改后恢复时，只记录有效组合和可能原因。

一套 ESP32-S3 与 ST7789 的面包板掌机使用 2 MHz、模式 0 和更长的复位等待后能显示游戏。该数值只作同类装配的试验起点。不同模组按各自规格和实测结果选择，不统一限速。每个时钟传 1 位时，全屏像素的理论传输时间为宽 × 高 × 每像素位数 ÷ 时钟频率。注明统计的是应用循环次数、局部更新次数还是实际全屏帧率。

## 从电源轨生成接线

在原始清单填实际的零件和信号线。把电源与地脚记录在各元件的 powerPins，生成器会合并同网需求，实际分配跳线。下例为 USB 供主控、按键接地的字段片段。

```json
{
  "breadboards": "auto",
  "parts": [{"id": "mcu", "powerVia": "USB", "powerPins": {"GND": "GND"}}]
}
```

以上片段只展示供电字段。插接件在 modelEvidence.pinRowsMm 列每组物理引脚的 [首针X,首针Z,每脚ΔX,每脚ΔZ,脚数]（毫米）。不规则脚可逐脚写为一行。首行的首针对准 mount.at。实际项目结构见 [experiment.json](../assets/pico-button/experiment.json)。型号已核实的管脚才放入 powerPins。有正电源输入的器件在 modelEvidence.supplyInputs 列出该管脚允许的本平台电压，例如 Pico 的 VSYS 可填 ["3.3V","5V"]；相应数据手册来源 scope 包含 power。例如 VIN 或 VCC 只表示引脚名称，输入电压必须查对应板型。按键等无源件需要接地的一端也按同样方式声明。板载元件用 onboard 写实际宿主板 ID，供电和机械装配随主板。程序信号仍写在 wires。供电线按终点生成稳定 ID，例如 supply/pico/VSYS。教学跳转可引用这个 ID。

- 新实验省略 breadboards 或填 `"auto"`。生成器按器件占地、整组插脚和跳线余量试小板、大板及拼板，将首孔写入 part.mount。手工指定板时也要分配有效插位。STD400 是 400 孔、85 × 55 mm、30 列，每条电源轨有 25 孔。STD830 是 830 孔、165 × 56 mm、63 列，每条轨有 50 孔。两种板的五孔组均匀排列，红、蓝丝印各自贯穿全长。导电分组独立记录。标准长板默认在同一半段取电，若确需跨越已知断点则画出跳线。
- 手排横向拼板只需依次列出各板。若拆去两块标准板相向的电源轨并排拼装，在前一块指定 `"removeRailSide":"J"`，后一块指定 `"removeRailSide":"A"`。生成器将相邻塑料板边合拢，信号区保留中央槽和 2.54 mm 孔距，两块板的电源轨分别布线。孔号、针脚吸附、跳线和承托范围共用装配坐标。外形来自本次规格图，厚度和拆轨后的塑料边缘作展示近似。BB400、BB830 仍供明确指定该品牌的工程使用。
- 其他同结构实物在项目的 carrierProfiles 中以新的型号名登记。记录 model、source（厂商图纸或具名实测记录）、sizeMm（长、宽、厚）、columns（A–J 的列数）、railSections（各电气独立段包含几组五孔）、railStartX（各组首孔的 X）和 railZ（A+、A-、J+、J- 的 Z）。实物丝印通长时可设 `"continuousRailMarkings":true`，导电分组由 railSections 记录。坐标原点在板体中心。该渲染器支持 2.54 mm 网格、两组各五孔、7.62 mm 中槽及两侧电源轨。其他结构按其图纸适配几何与导通关系。标准板拼接时，各块使用独立 ID，直接选择 STD400 或 STD830。
- A、J 表示靠近哪一侧信号区。默认 5V 分到 A+，3.3V 分到 J+，GND 分到 A-。元件可设 groundRail 或 positiveRail 选择另一条同极性轨，靠近相应接口取电。每个轨段只能接一个电位。自动布局同时分配 powerBoard；手工多板布局逐件填写 powerBoard。分段轨用 powerSection（从 1 起）。程序自动画出实际使用的同网轨之间的跳线；未使用电压和未使用轨保持空闲。确有外部进线时，外部电源保留 5V、3.3V、GND 三端，位置固定在初始装配的板外，可沿桌面移动。
- 旧工程重新出页时，保留信号及源码，按原板号补型号和尺寸证据。把原来的电源直连改为用电件的 powerPins，移除手工绘制的示意电源和面包板。硬件清单的面包板、电源和杜邦线按本次装配生成，其余物料照实填写。电源模块代表供电接口，其绘图大小不作为购买规格。
- 核对开发板允许的电源输入及 USB 同时连接条件。板型要求 USB 供电时，在该板写 powerVia 为 USB，并附 power 来源；保持外部正极与该板断开，只接实验所需的共地及外设供电。正轨的 5V 与 3.3V 不能互接，数字输入脚的允许电平另行核对。检查稳压输出、插孔触点与跳线对实际负载（含启动、堵转电流）的承受能力；超出时换合适器件或说明需要独立的功率回路，不能把超额定接法画成可用方案。

## 检查与打包

以技能目录为起点。第一次运行时先检查宿主能力，再由选定的本次零件生成引脚配置。下列前两条命令可在编写应用前运行，第三条在实际源码、上手说明和检查项齐备后执行。

```sh
python -B -X utf8 scripts/doctor.py
python -B -X utf8 scripts/pin_plan.py 项目/experiment.json
python -B -X utf8 scripts/prepare_experiment.py 项目/experiment.json
```

将参数换为本次项目的实验数据。需要为页面准备数据时，加 `--output 项目目录/workbench-data.json`。输出含规范化换行的源码、每个文件原始字节的 SHA-256、讲解点当前的行号，以及原始元件与连线数据。组装单文件 HTML 时将它嵌入 JSON 数据块，读源码进行语法高亮，再渲染元件、端点和跳转。

工具检查两端、信号角色、已声明的逻辑电平、电流合计、相关文件和教学锚点。资料真伪、物理接线、实际电压和运行结果仍要分别核实。驱动内部、复杂宏和非标准总线按[电气检查](electrical.md)另行复核。

## 示例的硬件依据

示例采用原版非无线 Raspberry Pi Pico 的板载 LED，按钮一端接 GP15，一端接负轨，Pico 的 GND 也接该轨。独立运行由外置电源经 5 V 轨接 VSYS。下载脚本时先拔掉外部正极跳线，再接 USB；独立运行前拔下 USB，再恢复外部供电。GP15 启用内部上拉，按下读到低电平。装有对应 MicroPython 时，将脚本保存到设备为 `main.py`；首次安装解释器使用该板型的 UF2。选用不同板型时重新核对引脚和加载方式。[Pico 板卡与引脚](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html) · [Pico 的 MicroPython 运行方式](https://www.raspberrypi.com/documentation/microcontrollers/micropython.html) · [MicroPython Pin 接口](https://docs.micropython.org/en/latest/library/machine.Pin.html)

## 页面字段

实体实验由 parts 和接线生成 hardwareList，按每件实际用量列出。单独的选购清单在 hardwareList 中逐行填写两个字符串，例如 [["显示屏 ×1","GMT020-02-8P · 2 英寸 ST7789 SPI"]]。只有这两项进入清单表格。单独的清单用 view=hardware 复用同一张表。files 的 label、guideTitle、secondary 分别是左栏功能名、右栏讲解标题、是否归入辅助文件。stops 的 label 是小标题，note 解释该行。

ESP 网页烧录使用 flash 对象。target 与 usb 写实物目标板及接口，chip 使用 esptool 芯片名，flashBytes 写实际闪存字节数。在 images 中按递增地址给出本次发布的 path（项目相对路径）、offset 和 sha256，构建时将核验的固件嵌入 HTML。合并镜像按真实写入基址作为一项 images 提供，分段镜像按构建工具导出的刷写布局完整提供。交付前从最终 HTML 取出镜像，和这次构建的偏移、SHA-256 逐项比对。


带有 VCC、VIN、3V3 等端子及地脚的模块须区分供电方向。用 `modelEvidence.supplyInputs` 记录输入脚与可用电压，用 `modelEvidence.supplyOutputs` 列出资料中明确标出的输出脚，并引用 power 范围的资料。仅接开关触点的被动元件按实际通断关系记录。

## I²C 共线

助手根据已核对的接口资料填写下面的字段。把示例端子和地址替换成本次实物与代码中采用的值。给使用 I²C 的模块声明 `"interface": "I2C"`。若已有 `i2cAddress`，它也参与一致性检查。这两个字段描述实际使用的协议。仅凭屏幕上印有 SDA、SCL，无法确定它采用 I²C 还是 SPI。

```json
{
  "i2cBuses": [{
    "id": "i2c0",
    "pullupVoltage": 3.3, "pullupOhms": 4700, "frequencyHz": 100000, "maxHz": 100000,
    "controller": {"part": "mcu", "sda": "GPIO21", "scl": "GPIO22"},
    "devices": [
      {"part": "screen", "sda": "SDA", "scl": "SCL", "address": "0x3C"},
      {"part": "sensor", "sda": "SDA", "scl": "SCL", "address": "0x44"}
    ]
  }]
}
```

按导线连通关系检查每个标出的端子。并联外设可从上一模块继续接线。不同物理总线可复用地址，同一对 SDA/SCL 上重复地址会停止出页。多路复用器、动态地址等需要另做验证，不走普通总线自动放行。自动检查适用于普通七位外设；十位寻址、动态地址、上拉组合和驱动时序需专项核对。校对标准可查 [NXP I²C 总线规范](https://www.nxp.com/docs/en/user-guide/UM10204.pdf)。

## 让源码常量和接线对应

在配置文件的 files 条目中填 `sourceConstants`。生成器读取该文件的真实内容，比较常量值与本次接线。新项目可把常量集中在 pins.h 或 pins.py，让驱动直接使用它们。下面三种写法分别用于总线针脚、设备地址和普通按键。

```json
{"path":"pins.py","role":"接线配置","sourceConstants":[
  {"name":"SDA_GPIO","bus":"i2c0","line":"sda"},
  {"name":"DISPLAY_ADDR","bus":"i2c0","device":"screen"},
  {"name":"BUTTON_PIN","terminal":["mcu","GPIO15"]}
]}
```

Python 支持单一的顶层整数赋值及 const(整数)。C/C++ 支持独立一行的字面常量、GPIO_NUM_n 和 #define。GP15、GPIO15 对应编号 15；D1、PA3 等板级命名应据所用框架填写 modelEvidence.codePins，例如厂商确认 D1 对应编号 5 时填 `{"D1":5}`。复杂表达式、库内动态映射、驱动是否确实引用该常量，需要复核对应源码或板上观察。

## 将烧录固件与实物和源码对应

- 在实际开发板的私有核对项中记录 `chip` 和 `flashBytes`。在项目 `flash.part` 填同一元件 ID。填写目标板的已确认 USB 口，保持板上标记与页面一致。
- 由生成器在本次编译时写入 `flash.sourceHashes` 和 `flash.buildInputs`。前者关联代码页，后者关联当前工程输入、所选环境。编译后的源清单摘要和发布镜像在交付前再次检查。旧格式的发布记录从原项目重新构建。
- 分区表使用构建的实际偏移（默认 0x8000）。若自定义了偏移，在 `flash.partitionTableOffset` 写十进制字节地址。比对固件头、目标芯片、分区表和应用镜像。ESP-IDF 项目以构建目录的 flasher_args.json 及对应文件为依据。[乐鑫分区表](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-guides/partition-tables.html)
- 现成的标准串口烧录器支持 ESP32、S2、S3、C2、C3、C6、H2、P4 对应的芯片目标。该列表只说明芯片目标，不能保证每款开发板都适配。不要把需烧录的项目改标为脚本来通过验收。
