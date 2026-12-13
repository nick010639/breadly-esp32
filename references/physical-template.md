# 从现成三维实验台开始

同包带有可离线出页的渲染器、可选面包板规格、板外电源示意、透视相机及端点拾取。HTML 内嵌运行库、实验数据和源码，可直接双击。下列路径以技能目录为起点。

新实验先读[ESP32 选件、供电和引脚](electrical.md)。以下[旧版 Pico 示例](../assets/pico-button/models.js)仅供渲染器回归。用户实验须先确定其实际采用的那款零件，再按对应图片和引脚资料制作。把输出路径改到当前实验项目里。

```sh
python scripts/build_workbench.py assets/pico-button/experiment.json assets/pico-button/models.js --output YOUR_PROJECT/pico.html
```

换零件时，把实验自己的接线、真实源码、教学锚点和验收动作填进 [experiment.json](experiment-data.md)，为这次装配提供一个本地可信的 models.js。生成器会把两者装进同一页。本次照片核准的单件和用户明确沿用的功能可继续使用，将默认首屏替换为符合本规范的三维画布。保留原项目已支持的功能。

## 模型接口

models.js 定义函数 `makeAssembly(kit, experiment)`。尺寸单位统一用毫米，X、Z 为桌面，Y 为高度。kit 提供 Three.js 的常用类型和 `box`、`plate`、`cylinder`、`label`、`material`。可组合程序化几何，也可把项目已有 CAD 转成内嵌网格。单文件成品中的模型不再从 CDN 或本机绝对路径加载。

| 返回字段 | 用法 |
| --- | --- |
| 面包板和电源 | 新实验省略 breadboards 或填写 `"breadboards": "auto"`，由生成器按本次零件计算 STD400、STD830 或拼板的板号与孔位。手工布局可显式列出各块规格与位置。在各用电件声明 powerPins。渲染器统一建立板体、实际需要的外部电源、供电轨、跨板跳线和逐孔接线。models.js 只提供项目零件。 |
| parts | 以实验的元件 id 为键。每个元件给 mesh、pins，可给 note 说明外形依据，保留在项目记录。pins 用项目端子名，值为元件局部的 [x,y,z]。 |
| mount、size、body | 实物在 modelEvidence.sizeMm 给出主体 X、Z 和高度（裸 PCB 则填板厚）。模型 size 对应该主体的前两项；有伸出接头或引脚时，以 body 引用实际板体或外壳网格。所有独立元件在 modelEvidence.pinRowsMm 列全体真实插脚，并绘出插入板面的针脚实体。自动布局写入元件的 mount.board 和首孔 mount.at；手工布局可在清单元件或模型中给出这两个字段，跨板插脚用 mount.allowed 列出所用板。模型另给 mount.pegs 时须与每个实际插脚相符。坐标以主体中心为 X/Z 原点，主体外形与连线空孔一起参与验收。 |
| at、yaw、fixed、parent | 只有外部电源可自由放在桌面。独立元件须插板，fixed 只控制能否移动。原本集成的器件用 parent 和局部 at 随真实宿主安装。 |
| routes | 以接线 id 为键，可给 color、rise、side 调整线色、拱高和侧向绕行。fromRow、toRow 表示同一导电排内首选的空孔。所用端子尚有歧义时，先隔离这条连接。 |

排布时可将整个模块在板面内转向。mount.turn 表示绕 Y 轴的四分之一圈数（0 至 3），针序随实体转动。插好之后锁定朝向。转接件与模块确实组成刚性插板总成时，按本次资料把二者一起建模，以总成实际外廓和底部排针参与排布，采购清单列明配件。独立屏幕不能用指向开发板的 parent 代替实际安装。

顶栏固定显示 Made by Z、竖线、AI硬件试验台和本次项目名。title 是完整项目名，较长时用 shortTitle 指定简短显示名。实验默认进入「互动接线」。模型和侧栏互相选中，选线显示两端，复位恢复装配和观察方向。拖中心圆片可平移，拖箭头可沿单轴移动。板外电源可以拖外环在桌面内旋转。对没有实际源码或串口的实验，按真实能力提供运行或验证内容。

每条实际连线均需已确认，端子的局部坐标与实物针序对应。

用实体网格的 name 标出本次照片能辨认的部件。装配页对每个 parts[id].mesh 单独取景。多件 model 页用零件 ID 命名包含整件的组，主体网格沿用 id-body。交付前用[照片比对命令](component-research.md)从同一份模型生成逐件对照图。定制实物页同样把这份完整模型嵌入 `<script id="bench-model-factory">` 并用它生成场景，检查器会从最终 HTML 读取并核对。

## 仅展示元件或外观

同一条 build_workbench.py 命令也接受单件清单。指定 view 为 model，为所选型号提供尺寸与来源，例如仅展示厂商产品时标记 hardwareScope 为 catalog，再为这块 ESP32 板提供其 modelEvidence。复现用户手里的板子时采用默认的 owned，先核对实物。

在 models.js 定义 `function makeModel(kit, project)`，返回本元件自己的 THREE.Group 或 Mesh。kit.T 和 kit.box、kit.plate 等与装配模板相同。单件模型默认用整体测量，若尺寸资料描述裸 PCB，则给板体网格命名为零件 ID 加 -body。多件展示为各实体使用此命名或用其 ID 命名，以便逐件检查主体是否符合毫米尺寸。模型资料可在画布角落展开。模型页自动按外形居中、缩放，摄像机可绕到背面。默认没有面包板、实验侧栏和导航。

专用页面要保留原传感器拾取或设备接口时，用 scripts/page_shell.py 的 `render_header(title, navigation=..., actions=...)` 和 `STYLE.read_text(encoding="utf-8")` 生成顶栏。导航参数只传可信的本地控件 HTML。单件省略 navigation；实验传真实按钮，默认给「互动接线」设置 aria-current="page"。桌面维持一行，窄屏实验自动分两行。

## 检查最终页面

在装有 Playwright、Pillow 和 Chromium 的开发机执行。可用 `--browser` 指定已有的 Chrome 可执行文件。使用成品的读者只需要支持 WebGL 2 的浏览器。

```sh
python scripts/check_workbench.py YOUR_PROJECT/pico.html --capture YOUR_PROJECT/checks --hardware-manifest assets/pico-button/experiment.json
```

加 --view model、--view experiment 或 --view hardware 可断言页面类型。每个带「互动接线」的成品都须通过右键拖动测试，定制页面也适用。检查器从画布中部按住右键向右下拖动，核对整幅画面发生平移、观察方向和距离保持稳定。工具断网打开成品，检查署名、短标题、导航、首屏主画布、WebGL 上下文、拖动空白区域后的像素变化和窄屏宽度，输出初始、绕转及手机截图。随后实际看图核对针位和遮挡，点线看两端，移动零件，核实吸附、连线跟随、复位、全屏及已有教学功能。测到图像变化仅说明画面响应拖动，透视关系、建模精度与电气接法仍须独立检查。

Pico 示例按官方机械图和引脚图建立主板，按两脚按钮的 6 × 6 × 7 mm 主体与 5.08 mm 脚距放置按键。实物型号与资料随实验记录。[机械尺寸](https://pip-assets.raspberrypi.com/categories/610-raspberry-pi-pico/documents/RP-008308-DS-1-pico-product-brief.pdf) · [引脚图](https://pip-assets.raspberrypi.com/categories/610-raspberry-pi-pico/documents/RP-008309-DS-1-Pico-R3-A4-Pinout.pdf)

随包 three-kit.min.js 使用 Three.js r169、OrbitControls 和 RoundedBoxGeometry，MIT 许可随运行库内嵌。原项目已有同等渲染器时可以直接复用。

## 独立采购清单

用户明确只要选购建议时，同一个生成器只需要一个 JSON。以 `shopping.json` 为例：

```json
{"view":"hardware","title":"按键实验选购","hardwareList":[["开发板 ×1","按本次选型填写型号"],["按键 ×1","按本次选型填写规格"]]}
```

```sh
python scripts/build_workbench.py shopping.json --output shopping.html
python scripts/check_workbench.py shopping.html --view hardware --hardware-manifest shopping.json --capture checks
```

完整实验的源码、配线、3D 和固件都须内嵌在交付的单文件。随包轻量示范使用相邻脚本以满足发布大小要求，向学员单独发送时先用生成命令生成独立 HTML。
