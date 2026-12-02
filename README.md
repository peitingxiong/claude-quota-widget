# Claude Quota Widget 🐻

A small, cute desktop widget that shows the **5-hour** and **7-day** Claude subscription usage (Pro / Max / Team)
of one or more Claude Code logins: on this computer, or on remote machines over ssh.

![screenshot](docs/screenshot.png)

> Unofficial community tool, not affiliated with or endorsed by Anthropic.

[中文说明](#中文说明)

## Features
- Per-account bars for the 5-hour and 7-day windows, percentage used, and time until the window resets.
- Several accounts at once: local logins (`claude` on this PC, any config dir) and remote logins over ssh.
- Shows the e-mail of the login it really measured, so a wrong login is easy to spot.
- Mood face and a short message per account; pastel colours: mint < 60 %, peach 60–85 %, strawberry ≥ 85 %.
- Chinese or English UI; drag anywhere; right-click menu (refresh / always on top / quit); position remembered.

## How it works (and what it costs)
There is no public "read usage only" API. Each refresh, `claude_quota_probe.py` makes **one tiny Claude Code call**
per account (haiku, no tools, one-word system prompt, about 600 tokens) with `--output-format stream-json --verbose`.
The CLI then prints a `rate_limit_event` with the account's usage windows, and the probe turns it into JSON.
That call itself counts toward usage, but very little: at the default 5-minute refresh it does not move the
percentage visibly. Raise `refresh_seconds` to spend less.

The `rate_limit_event` format is internal to Claude Code and may change between versions.

## Requirements
- Linux desktop with GTK 3 for Python (tested on Ubuntu, GNOME on X11):
  `sudo apt install python3-gi gir1.2-gtk-3.0 python3-gi-cairo`
- [Claude Code](https://docs.anthropic.com/en/docs/claude-code) logged in with a Claude subscription
  (`claude auth login`), on this computer for local accounts and on the server for ssh accounts.
- For ssh accounts: key-based ssh login (`ssh my-server` works without a password) and `python3` on the server.
  Nothing has to be installed there: the probe script is piped over ssh.

## Install
```bash
git clone https://github.com/peitingxiong/claude-quota-widget.git
cd claude-quota-widget
./install.sh              # add --autostart to start at login
```
Or run it straight from the folder: `/usr/bin/python3 claude_quota_widget.py`

## Configure
`~/.config/claude-quota-widget/config.json` (copy `config.example.json`). Without a config the widget shows this
computer's default Claude Code login.

| key | meaning |
|---|---|
| `language` | `"zh"` or `"en"` |
| `refresh_seconds` | how often to read usage (default 300) |
| `always_on_top` | keep the widget above other windows |
| `accounts[].name` / `emoji` | label shown in the widget |
| `accounts[].type` | `"local"` or `"ssh"` |
| `accounts[].config_dir` | Claude Code config dir of that login (default: the CLI default, `~/.claude`) |
| `accounts[].host` | ssh host (for `"ssh"`) |
| `accounts[].python` | python on that machine (default `python3`) |

A second login on the same computer: `CLAUDE_CONFIG_DIR=~/.claude-second claude auth login`, then add an account
with `"config_dir": "~/.claude-second"`.

Check one account by hand:
```bash
python3 claude_quota_probe.py --config-dir ~/.claude
ssh my-server python3 - --config-dir ~/.claude < claude_quota_probe.py
```

## Privacy
Everything stays between your computer, your servers and Anthropic: the widget runs the Claude Code CLI you already
use and never reads or sends your login tokens itself. No telemetry.

## License
MIT

---

## 中文说明

一个可爱的桌面小窗口，实时显示一个或多个 Claude Code 登录账号的 **5 小时**和 **7 天**订阅额度（Pro / Max / Team）。账号可以登录在本机，也可以通过 ssh 登录在远程服务器上。

> 非官方社区工具，与 Anthropic 无关。

**功能**
- 每个账号两条进度条：5 小时和 7 天窗口的已用百分比，以及多久后回满。
- 可以同时看多个账号：本机的（任意配置目录），以及通过 ssh 查看服务器上的。
- 显示实际查到的登录邮箱，登错账号一眼就能看出来。
- 每个账号有心情表情和一句小提示；颜色：薄荷绿 < 60%，蜜桃橙 60–85%，草莓粉 ≥ 85%。
- 中英文界面；可以随意拖动；右键菜单：刷新 / 总在最前 / 退出；窗口位置会被记住。

**原理和代价**：官方没有"只查额度"的公开接口。每次刷新时，`claude_quota_probe.py` 会对每个账号发一个很小的 Claude Code 请求（haiku、不带工具、约 600 token），从 CLI 输出的 `rate_limit_event` 里读出额度。这个请求本身也算用量，但非常少。想更省，就调大 `refresh_seconds`。`rate_limit_event` 是 Claude Code 的内部格式，以后的版本可能会变。

**安装**
- 先装 GTK：`sudo apt install python3-gi gir1.2-gtk-3.0 python3-gi-cairo`
- 确保要查的机器上 `claude auth login` 已经登录。
- 运行 `./install.sh`（加 `--autostart` 开机自启），或者直接运行 `/usr/bin/python3 claude_quota_widget.py`。

**配置**：`~/.config/claude-quota-widget/config.json`，参考 `config.example.json` 和上面的表格。ssh 账号需要能免密登录服务器，服务器上有 `python3` 就行，不用另外安装任何东西。
