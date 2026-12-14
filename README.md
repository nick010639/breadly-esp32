<h1 align="center"><img src="docs/images/breadly.svg" width="36" height="36" alt=""> breadly-esp32</h1>
<p align="center"><strong>Vibe Coding for Hardware</strong></p>

Breadly is an **ESP32 Agent Skill for Codex**. Describe a device in one sentence and confirm your parts. Get one offline guide with 3D models of your hardware, interactive breadboard wiring, source code and flashing instructions.

<p align="center">
  English · <a href="README.zh-CN.md"><strong>简体中文</strong></a>
</p>
<p align="center">
  <a href="LICENSE"><img alt="MIT License" src="docs/images/license.svg"></a>
  <a href="SKILL.md"><img alt="Codex Skill" src="docs/images/agent.svg"></a>
  <a href="https://nick010639.github.io/breadly-esp32/"><img alt="ESP32-S3 demo" src="docs/images/demo.svg"></a>
</p>
<p align="center"><a href="https://nick010639.github.io/breadly-esp32/"><strong>▶ Live demo</strong></a> · <a href="#quick-start">Quick start</a> · <a href="https://github.com/nick010639/breadly-esp32/releases/latest">Download Skill</a></p>

[![A desk timer taking shape, from an empty breadboard through wire-by-wire assembly to source code and flashing guidance](docs/images/tour-en.gif)](https://nick010639.github.io/breadly-esp32/)

## From one sentence to a desk timer

> “I want a quiet Pomodoro timer. Show the countdown on a color screen. Give me two buttons to adjust the time and one to start or pause.”

**What you get after confirming the parts** · The [ESP32-S3 example](https://nick010639.github.io/breadly-esp32/) has 27 guided steps, two 830-point breadboards, an ST7789 display, three switches and 20 jumpers. Click the middle button’s wire to see both sockets. In the source reader, follow the timer logic to the line that chooses a long break every fourth round.

The demo interface is in Chinese. Start with **互动接线** (Wiring) → **带我搭建** (Guide me). On a phone, tap **接法** first. You can explore the entire build without plugging in a board.

[Download the offline demo](https://github.com/nick010639/breadly-esp32/releases/latest/download/esp32-s3-pomodoro.html) · [Static view](docs/images/workbench.png)

## What Breadly does

| Your question | What the ESP32 Agent Skill helps you do |
| --- | --- |
| Which parts should I buy? | Compare board variants, module pinouts and dimensions. Ask for a shopping list before committing to a design. |
| Where does this wire go? | Rotate models based on your parts, step through the assembly and highlight the holes at both ends of a wire. |
| What does the button do? | Jump between code notes and the corresponding wire. Save individual source files. |
| Can I flash this build? | Compile the project, check its firmware images and review the target board before you select a serial port. |
| Can I share the lesson? | Hand someone a single HTML file with the 3D scene, code, instructions and checks. |

## Quick start

**Just exploring?** [Open the browser demo](https://nick010639.github.io/breadly-esp32/). You only need a WebGL 2 browser.

**Building your own project?** In an empty project folder with Node.js and npm installed, run this command to add the skill to Codex for that project.

```sh
npx skills add nick010639/breadly-esp32 --skill esp32-build -a codex
```

Open that folder in Codex. Type `$` and choose **breadly-esp32**, or invoke `$esp32-build` directly.

```text
$esp32-build I want a desk timer with a color screen and three buttons.
I have no parts yet. Suggest a beginner-friendly shopping list first.
```

If you already own parts, send clear pictures of the board, display and switches or specify their exact variants. Include pin labels, dimensions and a pinout if available. Breadly waits for your choice before planning the wiring. Once you confirm the parts, it checks references, models the assembly, maps wires to code and builds the guide. You connect and test the real device.

### Manual installation and upgrades

Download `esp32-build-<version>.zip` from [Releases](https://github.com/nick010639/breadly-esp32/releases/latest). Extract the **contents** into a folder named `esp32-build`. For a personal Codex installation, check that the file is at `~/.agents/skills/esp32-build/SKILL.md` or `%USERPROFILE%\.agents\skills\esp32-build\SKILL.md` on Windows. Keep experiments in a separate folder. Back up an existing installation before replacing it. Choose one installation method to avoid duplicates.

The repository and Codex menu use **breadly-esp32**. Existing installations keep the `esp32-build` folder and the `$esp32-build` shortcut. No migration is required. Other local agents can read [SKILL.md](SKILL.md) with its sibling files. The skill instructions and detailed engineering references are currently in Chinese.

## Six ways to use it

<details>
<summary><strong>Open six starter prompts and a reusable project brief</strong></summary>

1. **Start with an idea.** “Help me plan a desk pet that changes expression when I touch its head and sleeps when left alone. I’m new to electronics.”
2. **Use the parts I have.** “With the board, display and buttons in these photos, build a reaction timer. Change the screen color after a random delay and show how fast I press the button.”
3. **Shop first.** “Give me only a shopping list for a clock that also displays temperature and humidity. My budget is ¥50. Include search terms for Taobao.”
4. **Study one part.** “Make a rotatable 3D model of the board in my photos. Skip the wiring and code.”
5. **Extend an existing build.** “Add a buzzer for points and game over. Keep the other controls unchanged.”
6. **Troubleshoot.** “Flashing completed, but the screen is black. Compare my wiring photos with the display configuration and help me narrow it down.”

```text
$esp32-build I want to make [device] that [observable result].
My budget is [amount]. I already have [parts or photos].
Prefer affordable, solderless parts. Suggest a parts list first.
Wait for my exact hardware before designing the wiring.
Model those parts, write and compile the firmware, and generate
one offline 3D guide with flashing steps and checks I can run.
Explain each step in plain language.
```

</details>

## Hardware and software

| Task | What you need |
| --- | --- |
| Prototype | An ESP32 development board, a solderless breadboard and suitable low-voltage modules. [Reference parts](assets/parts.json) include ESP32-C3 and ESP32-S3 boards. Check each variant. |
| Create the guide | A coding agent with local file and command access. Python 3.11 is recommended. Model comparisons need images, Pillow, Playwright and a Chromium browser. PDF references may require Poppler’s `pdftoppm`. |
| Build firmware | PlatformIO or the project’s native toolchain. Initial dependency downloads and hardware research may require a network connection. |
| View or flash | A WebGL 2 browser for the guide. For web flashing, use a compatible desktop Chrome or Edge with Web Serial and a USB data cable. |

<details>
<summary><strong>Set up the build tools and generate your own guide</strong></summary>

Run these from the skill directory in a Python environment of your choice. Skip the Chromium download if the diagnostic finds a usable browser.

```sh
python -m pip install Pillow playwright
python -m playwright install chromium
python -B -X utf8 scripts/doctor.py
```

Once the agent has prepared and reviewed the project files and PlatformIO configuration, replace `YOUR_PROJECT` with the actual directory.

```sh
python -B -X utf8 scripts/doctor.py --run build_workbench.py YOUR_PROJECT/experiment.json YOUR_PROJECT/models.js --require-firmware --output YOUR_PROJECT/esp32.html
```

Read the [build reference](references/experiment-data.md) for native builds. To package the public skill, run `python -B -X utf8 tools/public_release.py`. Update the inventory if you add runtime assets, then test from a fresh extraction.

</details>

## FAQ

**Is this a circuit simulator?** The interactive wiring diagram teaches assembly and links it to code. It does not simulate your circuit or certify that real hardware works. Drag empty space to rotate, right-drag to pan, scroll to zoom and drag supported components to reposition them.

**Can I use the timer firmware on any ESP32?** The demo targets a specific ESP32-S3 N16R8 board. Its power budget record is incomplete. Verify the supply, pins, download port and flash layout for your hardware. The example was compiled and browser-tested up to the port picker. Physical flashing and operation remain unverified.

**What leaves my computer?** The downloaded lesson can run offline. Your assistant and toolchain may use the network. Review generated files before sharing because the HTML embeds code and may include firmware. Keep credentials, personal photos and device identifiers private.

**What else can I make?** Try a reaction game, a touch-controlled desk pet, an environmental display or a sensor lesson. For AI hardware development, plan which tasks run on the ESP32 and which need a computer or service.

## Roadmap

Proposed next steps include English controls for the interactive lesson, more photographed board variants with verified pinouts, and additional examples with documented bench tests. No release dates are promised.

## Made by Z

[Report an issue or suggest a project](https://github.com/nick010639/breadly-esp32/issues) · [Chinese beginner tutorial](README.zh-CN.md) · [MIT license](LICENSE) · [Third-party notices](THIRD_PARTY.md)

Include the exact board variant, reproduction steps and first error. Remove sensitive details before posting.
