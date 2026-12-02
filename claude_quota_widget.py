#!/usr/bin/python3
"""Claude Quota Widget: a small, cute desktop widget showing the 5-hour and 7-day Claude subscription usage of one or
more Claude Code logins, on this computer or on remote machines over ssh.

Unofficial; not affiliated with Anthropic. Usage is read with claude_quota_probe.py (one tiny Claude Code call per
account and refresh, about 600 tokens, which itself counts very slightly toward usage).

Run:      /usr/bin/python3 claude_quota_widget.py [--config PATH]
Config:   $XDG_CONFIG_HOME/claude-quota-widget/config.json (see config.example.json); without one, the widget shows
          this computer's default Claude Code login.
Controls: drag with the left mouse button; right click for refresh / always on top / quit.
Needs GTK 3 for Python (PyGObject): on Debian/Ubuntu `sudo apt install python3-gi gir1.2-gtk-3.0`.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shlex
import subprocess
import threading
import time
from pathlib import Path

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
import cairo  # noqa: E402
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

HERE = Path(__file__).resolve().parent
PROBE = HERE / 'claude_quota_probe.py'
CONFIG_HOME = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')) / 'claude-quota-widget'
WINDOWS = ('five_hour', 'seven_day')
BAR_W, BAR_H = 200, 12

DEFAULT_CONFIG = {
    'language': 'zh',
    'refresh_seconds': 300,
    'always_on_top': True,
    'accounts': [{'name': 'My Claude', 'emoji': '🐻', 'type': 'local'}],
}

TEXT = {
    'zh': {
        'title': 'Claude 额度小助手', 'five_hour': '5 小时', 'seven_day': '7 天', 'refreshing': '刷新中… ♡',
        'updated': '%H:%M 更新 ♡', 'refresh': '🔄 立即刷新', 'on_top': '📌 总在最前', 'quit': '👋 退出',
        'reset_done': '已经重置啦', 'reset_d': '{d} 天 {h} 小时后回满', 'reset_h': '{h} 小时 {m:02d} 分后回满',
        'reset_m': '{m} 分钟后回满', 'no_data': '还没读到数据，等一下下~', 'm0': '额度满满，放心冲呀~ 💪',
        'm1': '状态不错，继续加油~ ✨', 'm2': '用了不少啦，悠着点哦~ 🍵', 'm3': '快见底啦，歇一会儿吧~ 😴',
        'err': '连不上啦：{e}', 'e_net': '连不上服务器，网络或 VPN 断了吗？', 'e_ssh_auth': 'SSH 登录被拒绝了',
        'e_login': '登录过期啦，运行 claude auth login 重新登录~', 'e_verify': '这个账号要先去 Anthropic 验证门户验证~',
        'e_cli': '没找到 claude 命令，先装 Claude Code 吧', 'e_timeout': '没有回应，等会儿再试~',
    },
    'en': {
        'title': 'Claude Quota', 'five_hour': '5 hours', 'seven_day': '7 days', 'refreshing': 'refreshing… ♡',
        'updated': 'updated %H:%M ♡', 'refresh': '🔄 Refresh now', 'on_top': '📌 Always on top', 'quit': '👋 Quit',
        'reset_done': 'reset already', 'reset_d': 'resets in {d}d {h}h', 'reset_h': 'resets in {h}h {m:02d}m',
        'reset_m': 'resets in {m} min', 'no_data': 'no data yet, hang on~', 'm0': 'Plenty left, go for it~ 💪',
        'm1': 'Looking good, keep going~ ✨', 'm2': 'Used quite a bit, take it easy~ 🍵',
        'm3': 'Almost out, time for a break~ 😴', 'err': 'cannot read: {e}',
        'e_net': 'cannot reach the server (network/VPN down?)', 'e_ssh_auth': 'ssh login refused',
        'e_login': 'login expired: run `claude auth login`', 'e_verify': 'this account needs Anthropic verification',
        'e_cli': 'claude CLI not found: install Claude Code', 'e_timeout': 'no answer, will retry',
    },
}

CSS = b"""
window { background-color: transparent; }
label { color: #5b4660; font-family: "Noto Sans", "Noto Sans CJK SC", sans-serif; font-size: 11pt; }
.title { font-weight: bold; font-size: 13pt; color: #c2457a; }
.name { font-weight: bold; font-size: 11.5pt; }
.dim { color: #9b859e; font-size: 10pt; }
.small { color: #a993ab; font-size: 9pt; }
.msg { color: #b0607f; font-size: 10pt; }
.mood { font-size: 20pt; }
.pct { font-weight: bold; font-size: 11.5pt; }
"""


# ---------- data ----------

def load_config(path):
    cfg = dict(DEFAULT_CONFIG)
    try:
        cfg.update(json.loads(Path(path).read_text()))
    except FileNotFoundError:
        pass
    except ValueError as e:
        raise SystemExit(f'bad config {path}: {e}')
    return cfg


def probe_command(account):
    """Command that prints the probe's JSON line for one account."""
    config_dir = account.get('config_dir', '')
    if account.get('type', 'local') == 'ssh':
        remote = f"{account.get('python', 'python3')} - " + (f'--config-dir {shlex.quote(config_dir)}' if config_dir else '')
        return ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', account['host'], remote], PROBE.read_text()
    cmd = [account.get('python', 'python3'), str(PROBE)] + (['--config-dir', config_dir] if config_dir else [])
    return cmd, None


def friendly(error, t):
    e = str(error)
    rules = (('verification portal', 'e_verify'), ('authenticate', 'e_login'), ('oauth', 'e_login'),
             ('not logged in', 'e_login'), ('/login', 'e_login'), ('claude cli not found', 'e_cli'),
             ('timed out', 'e_net'), ('no route', 'e_net'), ('unreachable', 'e_net'),
             ('could not resolve', 'e_net'), ('permission denied', 'e_ssh_auth'), ('timeout', 'e_timeout'))
    for key, msg in rules:
        if key in e.lower():
            return t[msg]
    return t['err'].format(e=e[:40])


def fetch(account, t):
    """{'five_hour': {...}, 'seven_day': {...}} or {'error': friendly text}."""
    cmd, stdin = probe_command(account)
    try:
        r = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired:
        return {'error': t['e_timeout']}
    except FileNotFoundError as e:
        return {'error': friendly(e, t)}
    for line in reversed(r.stdout.strip().splitlines()):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if 'error' in d:
            d['error'] = friendly(d['error'], t)
        return d
    return {'error': friendly((r.stderr.strip().splitlines() or ['no output'])[-1], t)}


# ---------- drawing helpers ----------

def fill_colour(u):
    return '#7fd3ad' if u < 0.6 else '#ffbc7d' if u < 0.85 else '#ff8aa1'      # mint / peach / strawberry


def text_colour(u):
    return '#3f9f78' if u < 0.6 else '#d98a3d' if u < 0.85 else '#e0557a'


def mood(u, t):
    if u is None:
        return '🤔', t['no_data']
    if u < 0.3:
        return '😊', t['m0']
    if u < 0.6:
        return '🙂', t['m1']
    return ('😮', t['m2']) if u < 0.85 else ('😵', t['m3'])


def until(ts, t):
    left = int(ts - time.time())
    if left <= 0:
        return t['reset_done']
    d, rem = divmod(left, 86400)
    h, m = rem // 3600, rem % 3600 // 60
    return t['reset_d'].format(d=d, h=h) if d else t['reset_h'].format(h=h, m=m) if h else t['reset_m'].format(m=m)


def rgb(hex_colour):
    c = Gdk.RGBA()
    c.parse(hex_colour)
    return c.red, c.green, c.blue


def rounded(cr, x, y, w, h, r):
    r = min(r, h / 2, w / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def label(text='', cls=None, xalign=0.0):
    w = Gtk.Label(label=text, xalign=xalign)
    if cls:
        w.get_style_context().add_class(cls)
    return w


class PixelBuddy(Gtk.DrawingArea):
    """A little pixel creature with two sparkles."""
    PX = 3
    COLOURS = {'B': '#d97757', 'E': '#2b1d1a', 'S': '#f5d547', 's': '#f5d547'}
    GRID = (
        '..S.............',
        '.SSS............',
        '..S.BBBBBBBB....',
        '....BBBBBBBB....',
        '....BBEBBEBB...s',
        '...BBBEBBEBBB...',
        '...BBBBBBBBBB...',
        '....BBBBBBBB....',
        '....BBBBBBBB....',
        '.....B.B.B.B....',
        '.s...B.B.B.B....',
        '................',
    )

    def __init__(self):
        super().__init__()
        self.set_size_request(len(self.GRID[0]) * self.PX, len(self.GRID) * self.PX)
        self.set_valign(Gtk.Align.CENTER)
        self.connect('draw', self._draw)

    def _draw(self, _w, cr):
        for y, row in enumerate(self.GRID):
            for x, ch in enumerate(row):
                if ch in self.COLOURS:
                    cr.set_source_rgb(*rgb(self.COLOURS[ch]))
                    cr.rectangle(x * self.PX, y * self.PX, self.PX, self.PX)
                    cr.fill()


class Bar(Gtk.DrawingArea):
    """Capsule bar with a glossy highlight."""
    def __init__(self):
        super().__init__()
        self.set_size_request(BAR_W, BAR_H + 4)
        self.value = None
        self.connect('draw', self._draw)

    def set(self, value):
        self.value = value
        self.queue_draw()

    def _draw(self, _w, cr):
        y = 2
        cr.set_source_rgb(*rgb('#f6e3ec'))
        rounded(cr, 0, y, BAR_W, BAR_H, BAR_H / 2)
        cr.fill()
        if self.value is not None:
            w = max(BAR_H, BAR_W * self.value)
            cr.set_source_rgb(*rgb(fill_colour(self.value)))
            rounded(cr, 0, y, w, BAR_H, BAR_H / 2)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, 0.45)
            rounded(cr, 3, y + 2, max(0, w - 6), BAR_H / 3, BAR_H / 6)
            cr.fill()


# ---------- window ----------

class Widget(Gtk.Window):
    def __init__(self, cfg, state_path, fetcher=fetch):
        self.t = TEXT.get(cfg.get('language', 'zh'), TEXT['en'])
        super().__init__(title=self.t['title'])
        self.cfg, self.state_path, self.fetcher = cfg, Path(state_path), fetcher
        self.accounts = cfg['accounts']
        self.state = self._load_state()
        on_top = self.state.get('always_on_top', cfg.get('always_on_top', True))
        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_keep_above(on_top)
        self.set_resizable(False)
        screen = Gdk.Screen.get_default()
        visual = screen.get_rgba_visual()
        if visual is not None and screen.is_composited():
            self.set_visual(visual)
        self.set_app_paintable(True)
        self.connect('draw', self._paint_background)
        monitor = Gdk.Display.get_default().get_primary_monitor() or Gdk.Display.get_default().get_monitor(0)
        self.move(self.state.get('x', monitor.get_geometry().width - 440), self.state.get('y', 60))
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.data, self.updated, self.busy, self.rows = {}, None, False, []
        events = Gtk.EventBox()
        events.set_visible_window(False)
        events.connect('button-press-event', self._press)
        self.add(events)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        box.set_border_width(16)
        box.set_size_request(BAR_W + 160, -1)
        events.add(box)
        head = Gtk.Box(spacing=8)
        head.pack_start(PixelBuddy(), False, False, 0)
        head.pack_start(label(self.t['title'], 'title'), True, True, 0)
        self.status = label('', 'small', 1.0)
        head.pack_end(self.status, False, False, 0)
        box.pack_start(head, False, False, 2)
        for acc in self.accounts:
            top = Gtk.Box(spacing=6)
            top.pack_start(label(f"{acc.get('emoji', '🙂')} {acc.get('name', '')}", 'name'), True, True, 0)
            face = label('🤔', 'mood', 1.0)
            top.pack_end(face, False, False, 0)
            box.pack_start(top, False, False, 6)
            who = label('', 'small')                 # the login the probe really measured
            box.pack_start(who, False, False, 0)
            grid = Gtk.Grid(column_spacing=8, row_spacing=0)
            bars = {}
            for i, key in enumerate(WINDOWS):
                bar, pct, reset = Bar(), label('--', 'pct', 1.0), label('', 'small', 1.0)
                bar.set_valign(Gtk.Align.CENTER)
                pct.set_size_request(56, -1)
                grid.attach(label(self.t[key], 'dim'), 0, 2 * i, 1, 1)
                grid.attach(bar, 1, 2 * i, 1, 1)
                grid.attach(pct, 2, 2 * i, 1, 1)
                grid.attach(reset, 1, 2 * i + 1, 2, 1)
                bars[key] = (bar, pct, reset)
            box.pack_start(grid, False, False, 0)
            msg = label('', 'msg')
            msg.set_line_wrap(True)
            msg.set_size_request(BAR_W + 150, -1)   # px, not width_chars: that is measured on the emoji font
            box.pack_start(msg, False, False, 0)
            self.rows.append((bars, face, msg, who))

        self.menu = Gtk.Menu()
        item = Gtk.MenuItem(label=self.t['refresh'])
        item.connect('activate', lambda *_: self.refresh())
        self.menu.append(item)
        self.top_item = Gtk.CheckMenuItem(label=self.t['on_top'])
        self.top_item.set_active(on_top)
        self.top_item.connect('toggled', self._toggle_top)
        self.menu.append(self.top_item)
        self.menu.append(Gtk.SeparatorMenuItem())
        quit_item = Gtk.MenuItem(label=self.t['quit'])
        quit_item.connect('activate', lambda *_: self._quit())
        self.menu.append(quit_item)
        self.menu.show_all()

        self.connect('configure-event', lambda *_: self._save_later())
        self.connect('destroy', lambda *_: Gtk.main_quit())
        self.show_all()
        self.refresh()
        GLib.timeout_add_seconds(30, self._tick)

    def _paint_background(self, _w, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        grad = cairo.LinearGradient(0, 0, 0, h)
        grad.add_color_stop_rgba(0, 1.0, 0.957, 0.973, 0.97)
        grad.add_color_stop_rgba(1, 0.953, 0.925, 1.0, 0.97)
        rounded(cr, 1, 1, w - 2, h - 2, 18)
        cr.set_source(grad)
        cr.fill_preserve()
        cr.set_source_rgba(0.95, 0.70, 0.82, 0.9)
        cr.set_line_width(1.5)
        cr.stroke()
        return False

    def _load_state(self):
        try:
            return json.loads(self.state_path.read_text())
        except (OSError, ValueError):
            return {}

    def _save_later(self):
        if not getattr(self, '_save_pending', False):
            self._save_pending = True
            GLib.timeout_add(800, self._save)

    def _save(self):
        self._save_pending = False
        x, y = self.get_position()
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps({'x': x, 'y': y, 'always_on_top': self.top_item.get_active()}))
        except OSError:
            pass
        return False

    def _press(self, _w, e):
        if e.button == 1:
            self.begin_move_drag(e.button, int(e.x_root), int(e.y_root), e.time)
        elif e.button == 3:
            self.menu.popup_at_pointer(e)
        return True

    def _toggle_top(self, item):
        self.set_keep_above(item.get_active())
        self._save()

    def _quit(self):
        self._save()
        Gtk.main_quit()

    def refresh(self):
        if self.busy:
            return
        self.busy = True
        self.status.set_text(self.t['refreshing'])

        def work():
            results = [self.fetcher(acc, self.t) for acc in self.accounts]
            GLib.idle_add(self._done, results)
        threading.Thread(target=work, daemon=True).start()

    def _done(self, results):
        self.data = dict(enumerate(results))
        self.updated, self.busy = time.time(), False
        self._draw()
        return False

    def _draw(self):
        for i, (bars, face, msg, who) in enumerate(self.rows):
            d = self.data.get(i)
            who.set_text(f"↳ {d['account']}" if d and d.get('account') else '')
            who.set_visible(bool(d and d.get('account')))
            worst = None
            for key in WINDOWS:
                bar, pct, reset = bars[key]
                w = (d or {}).get(key) or {}
                u = w.get('utilization')
                if u is None:
                    bar.set(None)
                    pct.set_markup('--')
                    reset.set_text('')
                    continue
                u = max(0.0, min(1.0, float(u)))
                worst = u if worst is None else max(worst, u)
                bar.set(u)
                pct.set_markup(f'<span foreground="{text_colour(u)}">{round(u * 100)}%</span>')
                reset.set_text(until(w['resets_at'], self.t) if w.get('resets_at') else '')
            if d is None:
                continue
            if 'error' in d:
                face.set_text('🥺')
                msg.set_text(d['error'])
            else:
                f, m = mood(worst, self.t)
                face.set_text(f)
                msg.set_text(m)
        if self.updated and not self.busy:
            self.status.set_text(time.strftime(self.t['updated'], time.localtime(self.updated)))

    def _tick(self):
        if self.updated is None or time.time() - self.updated >= int(self.cfg.get('refresh_seconds', 300)):
            self.refresh()
        self._draw()
        return True


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--config', default=str(CONFIG_HOME / 'config.json'))
    p.add_argument('--state', default=str(CONFIG_HOME / 'state.json'), help='window position file')
    a = p.parse_args()
    Widget(load_config(a.config), a.state)
    Gtk.main()


if __name__ == '__main__':
    main()
