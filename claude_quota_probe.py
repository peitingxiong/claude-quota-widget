#!/usr/bin/env python3
"""Read the Claude subscription usage windows (5-hour and 7-day) of one Claude Code login.

How: one tiny Claude Code CLI call (haiku, no tools, one-word system prompt, about 600 tokens) with
`--output-format stream-json --verbose`. The CLI emits a `rate_limit_event` that carries the account's usage
windows. There is no public "read usage only" endpoint, so this call itself counts (very slightly) toward usage.

Prints one JSON line and exits 0:
  {"five_hour": {"utilization": 0.12, "resets_at": 1796215800, "status": "allowed"}, "seven_day": {...}}
or prints {"error": "..."} and exits 1.

Standard library only, so it also runs on a remote machine piped over ssh:
  ssh myserver python3 - --config-dir ~/.claude-work < claude_quota_probe.py

Usage:
  python3 claude_quota_probe.py                         # the CLI's default login (~/.claude)
  python3 claude_quota_probe.py --config-dir ~/.claude-work
Environment: CLAUDE_BIN = path of the claude executable (otherwise searched on PATH and in common install places).
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

PROBE_ARGS = ['-p', 'reply ok', '--model', 'haiku', '--output-format', 'stream-json', '--verbose',
              '--tools', '', '--system-prompt', 'x', '--strict-mcp-config']


def claude_bin():
    explicit = os.environ.get('CLAUDE_BIN')
    if explicit:
        return explicit
    on_path = shutil.which('claude')
    if on_path:
        return on_path
    candidates = [os.path.expanduser('~/.local/bin/claude'), os.path.expanduser('~/.claude/local/claude')]
    candidates += sorted(glob.glob(os.path.expanduser(
        '~/.vscode-server/extensions/anthropic.claude-code-*/resources/native-binary/claude')), reverse=True)
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def login_email(exe, env):
    """E-mail of the login the probe used (`claude auth status`), so a widget can show who it really measured."""
    try:
        out = subprocess.run([exe, 'auth', 'status'], env=env, capture_output=True, text=True, timeout=30).stdout
        return json.loads(out).get('email') or ''
    except (subprocess.TimeoutExpired, ValueError, OSError):
        return ''


def fail(message):
    print(json.dumps({'error': message[:300]}))
    sys.exit(1)


def main():
    p = argparse.ArgumentParser(description='Print the Claude usage windows of one Claude Code login as JSON.')
    p.add_argument('--config-dir', default='', help='Claude Code config dir of the login (default: the CLI default)')
    p.add_argument('--timeout', type=float, default=180)
    a = p.parse_args()
    exe = claude_bin()
    if not exe:
        fail('claude CLI not found (install Claude Code or set CLAUDE_BIN)')
    env = {k: v for k, v in os.environ.items() if k not in ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN')}
    if a.config_dir:
        env['CLAUDE_CONFIG_DIR'] = os.path.expanduser(a.config_dir)
    try:
        out = subprocess.run([exe] + PROBE_ARGS, cwd=tempfile.gettempdir(), env=env, capture_output=True,
                             text=True, timeout=a.timeout)
    except subprocess.TimeoutExpired:
        fail('timeout')
    last = ''
    for line in out.stdout.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('type') == 'result':
            last = str(e.get('result') or e.get('error') or '')
        if e.get('type') == 'rate_limit_event':
            windows = (e.get('rate_limit_info') or {}).get('unifiedWindows') or {}
            result = {name: {'utilization': w.get('utilization'), 'resets_at': w.get('resetsAt'),
                             'status': w.get('status')} for name, w in windows.items()}
            result['account'] = login_email(exe, env)
            print(json.dumps(result))
            return
    tail = (out.stdout.strip() or out.stderr.strip()).splitlines()
    fail(last or (tail[-1] if tail else 'no rate-limit event in the CLI output'))


if __name__ == '__main__':
    main()
