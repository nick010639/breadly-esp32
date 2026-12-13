# ESP32 面包板实验的选件、供电和引脚

这些记录由助手填。用户只需说出想做的效果、手上已有的零件，以及自己在意的限制。项目里保存私有原图和选用记录，网页只放适合公开的说明。每条技术判断都要能回到本次的实际版本。

## 买之前

先用 `python -B -X utf8 scripts/pin_plan.py --catalog` 查[零件卡](../assets/parts.json)。这是候选资料。每卡有来源、辨认线索和买错点。只有核对到同一厂牌、编号和修订版后才在相应 part 中写 `catalogId`。卡里缺少的数值仍须查实，卡片不代表已经拿到实物或通过实测。

| 候选件 | 选购时先排除什么 |
| --- | --- |
| [乐鑫 C3-DevKitM-1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c3/esp32-c3-devkitm-1/user_guide.html) | 核对双排各 15 针和数据线。不要把小尺寸同芯片板套到这张图 |
| [乐鑫 S3-DevKitC-1 v1.1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32s3/esp32-s3-devkitc-1/user_guide_v1.1.html) | 区分两个 USB 口，认准模组和存储器。板载灯占 GPIO38。兼容板另核 |
| [Adafruit 4566 AHT20](https://learn.adafruit.com/adafruit-aht20/pinouts) | 该板地址固定 0x38，时钟和数据分别由 10 kΩ 拉到 VIN。选已焊排针版，和 ESP32 直连时按 3.3 V 方案核对 |
| [Adafruit 367 轻触按钮](https://www.adafruit.com/product/367) | 核实常开触点、脚距和方向。先确认按下才会连通的两组脚 |
| [微雪 15867 彩屏](https://www.waveshare.com/1.3inch-LCD-Module.htm) | 核对驱动、接口和背光。只有 PH2.0 线座时无法按免焊直插件选购，优先换成有直排针的合适款式 |

卡片以外的屏幕和传感器同样可以用。记录能区分版本的型号、预焊情况、插板朝向、尺寸、针序、排距、供电电路、每路最大负载、逻辑电平、驱动和出处。芯片数据不能代替转接板电路。先估计主板会遮住几排孔、是否还剩同排跳线空孔，额外的转接板也要能整组上板。安装规则见[模型核对](component-research.md)。

## 选定之后的最小示例

**演示目标**　用原厂 ESP32-C3-DevKitM-1 的一枚外接常开按键，在串口里每按一次打印一次。该板的 IO3 对应 GPIO3，来自[原厂连接器表](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c3/esp32-c3-devkitm-1/user_guide.html)。按键的 A、B 是示例中的两个独立触点名，四脚开关要按自己的触点图逐脚替换。示例片段仅讲字段，不能用来确认用户零件。

1. 在 [hardware-review.json](hardware-intake.md) 记录当次实物供选择命令核对。主控存 `chip`、`flashBytes`、插脚图和物理方向。按键核对常开和按下导通的关系。
2. 在 experiment.json 填写下面的逻辑关系。补齐每个零件的 name、pins、modelEvidence、尺寸、来源、所有插脚位置、已经查实的 verifiedPins。主控的 `modelEvidence.codePins` 写 `{"IO3":3}`。USB 供电也要有 power 资料。由工具创建地线，wires 只写信号。
3. 此例没有从主控拉正电源给外设。实际开发板和按钮的插脚范围、跳线孔由核对后的三维模型决定。换板时重新选脚。

```json
{
  "view": "experiment",
  "breadboards": "auto",
  "parts": [
    {"id":"mcu","catalogId":"espressif-c3-m1","powerVia":"USB","powerPins":{"GND":"GND"}},
    {"id":"key","interface":"BUTTON","powerPins":{"B":"GND"}}
  ],
  "wires": [{"id":"press","name":"按键输入","kind":"signal","status":"confirmed","from":["mcu","IO3"],"to":["key","A"]}],
  "electrical": {
    "controller":"mcu","chip":"ESP32-C3","usbOnly":true,
    "usbCable":"Micro-USB 数据线，支持传输数据",
    "source":"乐鑫 ESP32-C3-DevKitM-1 用户指南，IO3 与 GND，USB 单独供电",
    "rails":{},
    "signals":{"key.A":{"role":"BUTTON","volts":3.3,"constant":"KEY_PIN","contacts":[["A"],["B"]]}}
  },
  "run":{"kind":"firmware","method":"通过开发板的 USB 转串口下载","steps":["保持断电，检查按键朝向和地线。","接上数据线，烧录并等待校验结束。","在串口监视器选择同一端口和程序使用的波特率。"]},
  "checks":[
    {"action":"短按一次按键","expect":"串口只新增一行。","ifFailed":"先确认端口和波特率。仍无反应时断电，核对信号和地是否接在两组不同触点。"},
    {"action":"按住两秒再松手","expect":"只在按下时新增一行。","ifFailed":"先看松开时是否仍读到低电平，再查按键消抖和按下沿判断。"}
  ]
}
```

执行 `python -B -X utf8 scripts/pin_plan.py 项目/experiment.json`。它先查选用记录、实体端子、装配和电源，再输出 constants、sourceConstants、setup 和 manual。将声明写进实际编译的头文件（此例为 `constexpr int KEY_PIN = 3;`），把绑定写进同一文件的 files 条目，初始化放入 setup。按键用 `pinMode(KEY_PIN, INPUT_PULLUP)`，松开读高，按下读低。程序需要消抖并且只在高变低时打印，长按不重复。不同的按钮编号不能推断触点分组。四脚件例如 `[["1","2"],["3","4"]]` 只在触点图确实如此时才填。

## 供电检查

- `powerPins` 将实际输入端子映射到 `5V`、`3.3V`、`GND`。每一项 `modelEvidence.supplyInputs` 默认必接，包括单独供电的背光。若 VIN 与 3V3 确为二选一输入，另填 `supplyAlternatives:[["VIN","3V3"]]`。输出脚只能按本板资料填入 `supplyOutputs`。不能把背光控制脚当稳定电源或把供电允许值当信号耐压。
- 外部电源方案在 `electrical.rails` 按实际电压分项。每项含 `source`、`capacityMA` 和 `loadsMA`。后者按“元件编号.端子”分别写同时工作峰值（例如 display.VCC、display.BL、mcu.5Vin）。容量是最弱一段的安全可用值，已扣去其他负载、热限制和设计余量。使用 mA 正数，不能用典型值假装峰值。电源有总功率限制时还要核算各路同时输出。若厂商只给整板总电流，不要随意拆分，先核查各路上限。
- 单 USB 供整机时写 `electrical.usbOnly:true`，主控填 `powerVia:"USB"` 和真实 GND。在资料证实主板 USB 供电时确能向外输出 3.3 V 的情况下，主控可填 `railOutputs:{"3.3V":"3V3"}`，在 modelEvidence 中填 `supplyOutputs:["3V3"]`、`outputVoltages:{"3V3":"3.3V"}`，相应输出脚须已核实。电源轨从该脚引入，清单不再额外添加外部电源。
- 有主控对外供电时，`regulatorReview` 记录稳压器、线缆、接口和主控峰值的依据。在 `electrical.usbBudget` 填 `availableMA`（USB 路径扣除余量后总能力）和 `boardPeakMA`（主板自身含无线峰值）。rails 对应容量只算剩余可给外设的部分。内置合计适用直通和线性稳压，主板加全部所带负载同时校验。转换效率、反灌、上电时序、短时浪涌需单独按电路复核。
- 显示的轨线可能贯穿整板，导通以实际金属夹片和资料为准。不同板、不同侧和中断的轨段分别布线。A 与 J 指靠哪行，`J-·2#4` 是靠 J 行负轨第二段的第四个孔，从数字 1 端数起。元件插脚与跳线使用同一导通组的不同孔。每次插拔或切换供电都先断电。下载时若 USB 与外部电源互斥，写清断开、下载和恢复的顺序。

## 信号与源码

- 每个外设信号端以 `外设ID.脚名` 在 signals 声明功能、常量名和主控侧电平。直连数字信号按 3.3 V 逻辑核验。5 V 模块必须查输出、上拉和高低电平门限。未证实兼容时换模块。电平转换或模拟输入另核实通道、衰减、量程和保护。参考[乐鑫硬件常见问题](https://docs.espressif.com/projects/esp-faq/zh_CN/latest/hardware-related/hardware-design.html)。
- role 以主控为参照。普通输入或输出用 IN、OUT，另可选 BUTTON、ADC、PWM、OD。SPI 用 SCK、MOSI、MISO、CS、DC、RST。先设外设 `interface:"SPI"` 再判定 SCL、SDA 是否为其时钟和数据。多块模块独立片选。单个常选器件须有 fixedSelect 依据。UART 外设 TX 对主控 RX，RX 对 TX，确为单向才写 simplex。外部纯电源附件用 powerOnly 说明。不要把两路输出并到一起。
- I²C 以[总线记录](experiment-data.md#i²c-共线)为准。每个总线项另填 pullupVoltage、pullupOhms（并联等效值）、frequencyHz 和 maxHz（所有器件及布线的共同限制）。同时检查上拉电流和上升时间。SDA、SCL 共用同一套常量，地址按设备绑定。同一条总线重复地址须改址或改用独立总线。
- 在 electrical.reservedPins 列出板载功能与不可用 GPIO 编号，analogPins 列出已核对的 ADC 编号。先避开启动、USB、下载和存储器引脚。确需复用的特殊脚须在 pinReviews 以字符串编号记录电路、上电状态和理由。S3 只有明确非八线存储器时才能填 octalMemory 为 false。芯片级检查仅缩小选择范围，实际引出取决于模组和开发板。查阅对应 GPIO 表 [ESP32](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/peripherals/gpio.html) · [S2](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s2/api-reference/peripherals/gpio.html) · [S3](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/gpio.html) · [C2](https://docs.espressif.com/projects/esp-idf/en/stable/esp32c2/api-reference/peripherals/gpio.html) · [C3](https://docs.espressif.com/projects/esp-idf/en/stable/esp32c3/api-reference/peripherals/gpio.html) · [C6](https://docs.espressif.com/projects/esp-idf/en/stable/esp32c6/api-reference/peripherals/gpio.html) · [H2](https://docs.espressif.com/projects/esp-idf/en/stable/esp32h2/api-reference/peripherals/gpio.html) · [P4](https://docs.espressif.com/projects/esp-idf/en/stable/esp32p4/api-reference/peripherals/gpio.html)。
- 常量定义与接线逐项核对。直接调用可检查 SPI.begin、[Wire.begin](https://docs.espressif.com/projects/arduino-esp32/en/latest/libraries/i2c.html) 和 [Serial1.begin](https://docs.espressif.com/projects/arduino-esp32/en/latest/libraries/serial.html) 等常见形式。宏、自定义驱动、复用控制器、板级默认值或高层库无法完全推断时，查真实调用和编译配置，在 electrical.driverReview 写文件、参数、依据和上板检查。自动检查不保证驱动内部行为正确。
- AI 联网项目把本地输入输出、正常回复、超时、断网和恢复分别写入 checks。不要把无线网络口令、访问令牌或私有配置打进网页和固件。脚本能查部分常见明文，打包前也要检查间接引用、环境注入和构建参数。

## 数据与兼容

每个独立实物对应一条 parts 记录。新实验由这些记录和实际线数生成清单，去掉手写 hardwareList，购买辨别提示用 purchaseNote，方向提示用 mountHint。单独选购清单仍使用 view=hardware。原始资料不放入提示。

已逐件比对过且未换款的旧项目允许按原记录复查，网页会提示电平和电流仍需复核。更换实物先处理旧确认，再登记新件，补全上述字段。运行 `scripts/prepare_experiment.py` 检查数据，再按[生成和验收](experiment-data.md)执行。旧回归例、卡片和本节说明均不能代替本次用户的实物选定。
