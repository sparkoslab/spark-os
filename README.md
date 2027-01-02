# Spark OS

[![License: free for personal use](https://img.shields.io/badge/license-PolyForm_Noncommercial_1.0.0-blue)](LICENSE) [![Commercial use: paid license](https://img.shields.io/badge/commercial_use-paid_license-orange)](COMMERCIAL_LICENSE.md)

One command and one page for every [Spark OS Lab](https://sparkoslab.github.io) app: cameras, 3D printer, deliveries, maps, your car, your lights, a map of what happens around you, a remote for your computer, your own films and music, a way into your home from outside, drawers that glow and labels for them, and AI agents you can talk to. It all runs on your own computer. No account and no monthly fee. Spark OS itself refuses internet addresses, and [every app that needs one is listed](#privacy).

![The Spark OS page with its apps](docs/desktop.jpg)

## Try it in 60 seconds

Nothing to connect, nothing downloaded but this repo. You need a Mac or Linux computer with Python 3.9 or newer, and git.

```bash
git clone https://github.com/sparkoslab/spark-os
cd spark-os
python3 -m spark_os serve --demo
```

Open <http://localhost:8330>. The apps in this demo are stand-ins, so you can press every button. Ctrl-C and it is all gone.

> **Tried:** the demo, on a Mac (Python 3.9) and in a bare Linux container (Python 3.14), clicked through in Chromium and in WebKit, the engine Safari uses. **Not proven yet:** the real apps through Spark OS with a real printer, camera server, mailbox, car or light, a real phone, Windows.

If you'd use it, a star helps other people find it. If something breaks, [open an issue](https://github.com/sparkoslab/spark-os/issues).

## Install it

```bash
./install.sh                               # checks your computer and adds the spark-os command
~/.local/bin/spark-os install all          # downloads the real apps, about 240 MB
~/.local/bin/spark-os up --demo            # starts them with made-up data
```

If `~/.local/bin` is on your PATH, `spark-os` alone is enough. The guides below write it that way.

Then leave out `--demo`, open **Setup** and connect what you have. The installer never asks for your password (no `sudo`). It adds one folder, `~/.spark-os`, and one command, `~/.local/bin/spark-os`.

## The commands

| Command | What it does |
|---|---|
| `spark-os doctor` | Looks at your computer: system, memory, graphics, git, Docker, and AI engines that are running. Says what is missing and how to fix it. |
| `spark-os init` | Asks a few questions and writes your settings. `--defaults` asks nothing, `--demo` turns on made-up data. |
| `spark-os install APP` | Downloads an app, or `all`. `--update` brings it up to date. |
| `spark-os up` | Starts the page and every installed app, and brings an app back if it crashes or hangs. |
| `spark-os serve` | Starts only the page. You start apps from there. |
| `spark-os status` | What is installed and what is running. |
| `spark-os down` | Stops everything. |

**A port is taken?** You get one line that names it and a command that works:

```
Printer not started. Port 8331 is taken by another program. Try: spark-os up --port spark-printer=18331
```

`--port 18330` moves the page itself. To make a change stay, put it under `ports:` in your settings.

## What's in it

| | What it does | State |
|---|---|---|
| [Cams](https://github.com/sparkoslab/spark-security-cams) | Every camera on one page, with alerts from Frigate | **Live.** Not tried on a real phone |
| [Printer](https://github.com/sparkoslab/spark-printer) | Watch and steer a Bambu Lab printer without the cloud | **Live.** Tested with a pretend printer, not a live one |
| [Orders](https://github.com/sparkoslab/spark-orders) | Orders and deliveries, read from your own mailbox | **Live** |
| [GPS](https://github.com/sparkoslab/spark-gps) | Maps and directions with nothing looked up online. Learns your pace, if you want | **Live.** Two demo cities. Not road-tested |
| [Auto](https://github.com/sparkoslab/spark-auto) | Your car in 3D, trouble codes, repair chat | **Live.** Scanner not tried on a real car |
| [Home](https://github.com/sparkoslab/spark-home) | Lights, plugs, cameras, climate, wall dashboard | **Live.** Not tried on a real bulb or plug |
| [Room](https://github.com/sparkoslab/spark-room) | Your AI agents on one board, and a Keeper that watches your apps | **Live.** Tested with pretend models, not a real one |
| [Voice](https://github.com/sparkoslab/spark-voice) | Talk to your own AI model, and cut in at any time | **Live.** Not tried with a person at a real microphone |
| [Cortex](https://github.com/sparkoslab/spark-cortex) | One memory for every AI model: notes and conversations as plain files | **Live.** Tried with one real model |
| [Remote](https://github.com/sparkoslab/spark-remote) | Your phone as a trackpad, keyboard and media remote | **Live.** Started from Spark OS it moves a practice screen; [its guide](https://github.com/sparkoslab/spark-remote#use-it-on-your-real-computer) shows how to control the real computer. Not tried on a real phone or Mac |
| [Eye](https://github.com/sparkoslab/sparks-eye) | Weather alerts, earthquakes, aircraft, ships, cameras and services on one map | **Live.** Not a warning system. Public feeds are off until you switch them on. Not tried on a real aircraft or ship receiver |
| [Stream](https://github.com/sparkoslab/spark-stream) | A home theater for your own films, shows and music, with recommendations that stay at home | **Live.** Web page only: no TV apps yet. Not tried on a real TV, phone or network drive |
| [VPN](https://github.com/sparkoslab/spark-vpn) | A private WireGuard tunnel into your own home, with nobody in between | **Live.** It makes the settings and checks them; you start the tunnel. No real tunnel has been tried with it yet |
| [Switch](https://github.com/sparkoslab/spark-switch) | One address for your own AI models, whichever is loaded and wherever it runs | **Live.** Answered through one real model. Switching not tried with a real Ollama, vLLM or llama.cpp |
| [Glow](https://github.com/sparkoslab/spark-gridfinity-glow) | Gridfinity drawers that light up from behind, in any size, for your 3D printer | **Live.** Checked by computer and in a slicer, not printed yet |
| [Labels](https://github.com/sparkoslab/spark-labels) | Two-color drawer labels for your 3D printer, from typed, pasted or spoken words | **Live.** Checked by computer and in a slicer, not printed yet. Not tried with a real voice |
| [Glass Orb V1](https://github.com/sparkoslab/spark-orb-v1) | A glass orb you print and build | **Build it.** v1.0 is in use; the v1.1 files aren't printed yet |
| [Dual Rack](https://github.com/sparkoslab/spark-dual-rack) | A printed tower for two small AI computers | **Build it** |
| [AMS Stacker](https://github.com/sparkoslab/spark-ams-stacker) | A printed frame that holds two AMS 2 Pro units over a Bambu Lab P2S, with nothing resting on the glass | **Build it.** Checked by computer and in a slicer, not printed yet |

For the three you build, `spark-os install` downloads the files and guide. There is nothing to start.

## What you can connect

![The setup page](docs/setup.jpg)

Everything is optional. An app you haven't connected shows made-up data.

| Thing | What you need |
|---|---|
| **AI model** | Ollama, LM Studio, llama.cpp or vLLM, on this computer or another one at home. Auto's repair chat uses this one. Room, Voice, Cortex and Switch find models themselves, on their own Setup pages. |
| **3D printer** | A Bambu Lab printer with **LAN Only** and **Developer Mode** on. Its address, serial number and access code are on its screen. |
| **Cameras** | A [Frigate](https://frigate.video) server. For one with a login, or cameras without Frigate, see the Cams guide. |
| **Mailbox** | IMAP and an app password. Gmail, Yahoo, iCloud and Fastmail work. Outlook.com doesn't. |
| **Car scanner** | A Bluetooth LE ELM327 adapter pairs inside Auto. A USB one goes in Setup and also needs `pip install pyserial`. |
| **Lights and plugs** | Open Home and press Setup. Tapo and Kasa need one free package: its guide shows how. |

**What computer?** The apps are light: any Mac or Linux computer with 8 GB of memory will do. AI models are the heavy part. They run well on Apple Silicon and NVIDIA cards, and slowly on anything else. `spark-os doctor` tells you which you have.

## How it works

```
   your browser                     your computer                              your home
 ┌──────────────┐     ┌────────────────────────────────────┐
 │ Spark OS page│────▶│ spark-os        localhost:8330     │
 └──────┬───────┘     │  ├ settings     ~/.spark-os        │
        │             │  ├ doctor       checks             │
        │ Open        │  └ watchdog     starts, restarts   │
        │             │       │                            │
        │             │       ▼  one program per app       │
        └────────────▶│  Cams     :8334 ───────────────────┼──▶ cameras, Frigate
                      │  Printer  :8331 ───────────────────┼──▶ 3D printer
                      │  Orders   :8333 ───────────────────┼──▶ your mail server (internet)
                      │  GPS      :8332                    │
                      │  Auto     :8321 ───────────────────┼──▶ car scanner, AI model
                      │  Home     :8335 ───────────────────┼──▶ lights, plugs, devices
                      │  Room     :8337 ───────────────────┼──▶ AI models
                      │  Voice    :8336 ───────────────────┼──▶ speech and AI models
                      │  Cortex   :8338 ───────────────────┼──▶ AI models
                      │  Remote   :8339                    │
                      │  Eye      :8340 ───────────────────┼──▶ receivers, Frigate, public feeds (internet, off at first)
                      │  Stream   :8341 ───────────────────┼──▶ your folders, addons you add (internet, none at first)
                      │  VPN      :8342 ───────────────────┼──▶ router, DNS, a name service you add (internet, none at first)
                      │  Switch   :8343 ───────────────────┼──▶ AI models
                      │  Glow     :8344                    │
                      │  Labels   :8345 ───────────────────┼──▶ your own speech program, if you have one
                      └────────────────────────────────────┘
```

Each app is its own repo and also works without Spark OS. [`registry.json`](spark_os/registry.json) lists them. Spark OS downloads an app with git, hands it your settings as its `config.json`, starts it, and looks every two seconds if it still answers. A `config.json` you wrote yourself is never touched. If an app stops six times in five minutes it stays off, and its card shows its last words. Logs are in `~/.spark-os/logs`.

It is plain Python and plain JavaScript, with nothing to install and no build step.

## Privacy

- **0 external cloud calls** is a rule in the code, not a promise: every connection Spark OS makes goes through [`net.py`](spark_os/net.py), which refuses internet addresses. The one exception is git, which gets apps from GitHub when you press Install.
- That covers Spark OS itself. The apps differ, and every app's card says who it talks to:

| Once installed | Apps |
|---|---|
| **Work offline.** They refuse internet addresses | Cams, Printer, Switch, Remote |
| **Work offline, until you add or switch on something** | **Eye:** public weather, earthquake, aircraft and map feeds. **Stream:** addons. **Room, Voice, Cortex:** a cloud AI model. **Auto:** an AI model at an internet address. **GPS:** a route server at an internet address. **Home:** devices at an internet address |
| **Work offline after one download** | **Glow, Labels:** the 3D engine, from PyPI, if you press the button. **Voice:** a Whisper model, if you fetch one |
| **Need the internet** | **Orders:** your mail server. **VPN:** the tunnel from your phone to your home, and a name service if you add one |

- The page answers only on this computer. It can't be opened from your phone yet. Some apps can be, on their own: see their guides.
- Your settings, passwords included, are in `~/.spark-os/config.yaml` as plain text that only your user account can read. The page never shows a saved password. To keep the mail password out of the file, set `password_env` there.

## How far it is tested

- On a Mac with Apple Silicon and Python 3.9 and 3.14: everything, including the sixteen real apps with their demo data, a killed app coming back, and `down` after a hard kill.
- On Linux: every test but the browser one, in a Debian 12 container with pretend apps. In a bare Debian 13 container with Python 3.14, `install all` and `up --demo` brought up all sixteen real apps. `doctor` also ran on an Ubuntu computer with an NVIDIA GB10.
- Not tried: Windows, a Raspberry Pi, Safari and Firefox, or weeks of running.
- The real apps read the settings Spark OS hands them and try to connect. We haven't yet had a real printer, Frigate server, mailbox, car, light or AI model on the other end.
- It doesn't start by itself after a reboot.

```bash
python3 -m unittest discover tests
```

The browser test also needs `pip install playwright` and `playwright install chromium`; without them it is skipped.

## The privacy gate

[`scripts/privacy_gate.py`](scripts/privacy_gate.py) looks for personal things in a repo before you publish it: home addresses, emails, keys, network names, data hidden in pictures. It reads every file and everything ever committed. It works on any git repo:

```bash
python3 scripts/privacy_gate.py ~/my-project --words ~/my-private-words.txt
```

## License

**Free for personal use**: your home, your home lab, learning and hobby projects, under the [PolyForm Noncommercial License 1.0.0](LICENSE). **If you use it to make money, you need a paid license**: [what counts, and how to get one](COMMERCIAL_LICENSE.md).

Everything up to commit [`4f76f84`](https://github.com/sparkoslab/spark-os/tree/4f76f84) came out under MIT, and those copies stay MIT.

Not made by or connected with Bambu Lab, Frigate or NVIDIA.
