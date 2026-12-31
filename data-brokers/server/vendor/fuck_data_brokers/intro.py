"""The agent that animates on the first interactive launch."""

from __future__ import annotations

import os
import sys
import time

from . import errors, prompts, storage


# Compressed 105 x 120 luminance samples of the side-profile icon.
AGENT_LIGHT = (
    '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'
)
AGENT_GREENS = ('122418', '1a3421', '22452b', '305a37', '406e43', '51834e',
                '65965c', '7ba96c', '92bb7e', 'aacc93', 'c2dfa9', 'def3c8')


def show_first_run_agent() -> None:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return
    try:
        '·•●'.encode(sys.stdout.encoding or 'ascii')
        directory = storage.home()
        if (directory / 'state.json').exists():
            return
        (directory / 'intro-seen').touch(exist_ok=False)
    except (errors.Oops, OSError, UnicodeEncodeError):
        return

    import base64
    import math
    import shutil
    import zlib

    light = zlib.decompress(base64.b64decode(AGENT_LIGHT))
    terminal = shutil.get_terminal_size()
    scale = min(1, max(1, terminal.columns - 1) / 105, min(40, terminal.lines) / 60)
    cols, rows = max(1, round(105 * scale)), max(1, round(60 * scale))
    cells = []
    for y in range(rows):
        for x in range(cols):
            samples = [light[sy * 105 + sx]
                       for sy in range(y * 120 // rows, (y + 1) * 120 // rows)
                       for sx in range(x * 105 // cols, (x + 1) * 105 // cols)]
            mean = sum(samples) / len(samples)
            cells.append(round(mean + .45 * (max(samples) - mean)) / 255)

    bayer = (0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5)
    coverage = (0, .3, .6, 1)
    colors = ['\033[38;2;%d;%d;%dm' % tuple(bytes.fromhex(rgb)) for rgb in AGENT_GREENS]
    ansi = (os.environ.get('TERM') != 'dumb' and 'NO_COLOR' not in os.environ
            and (os.name != 'nt' or bool(os.environ.get('WT_SESSION') or os.environ.get('ANSICON')) or prompts.windows_colour()))
    try:
        if ansi:
            print('\033[?25l', end='')
        for frame in range(36 if ansi else 1):
            fade = min(1, frame / 8, (35 - frame) / 8) if ansi else 1
            fade = fade * fade * (3 - 2 * fade)
            output = []
            last = None
            for y in range(rows):
                line = []
                for x in range(cols):
                    distance = (x / cols + .22 * y / rows - ((frame - 8) / 19 * 1.8 - .4)) / .10
                    peak = min(1, cells[y * cols + x] * (1 + .42 * math.exp(-distance ** 2)))
                    level = fade * .95 * peak ** .85
                    step = max(0, min(3, math.floor(level * 3 + bayer[y % 4 * 4 + x % 4] / 16 + .03)))
                    if ansi and step:
                        gain = min(1, (level + .06) / coverage[step])
                        ink = round(11 * math.sqrt(peak) * (.3 + .7 * gain))
                        if ink != last:
                            line.append(colors[ink])
                            last = ink
                    line.append(' ·•●'[step])
                output.append(''.join(line))
            # Redraw only the logo's own lines, leaving the final frame in scrollback.
            prefix = ('\033[%dA' % (rows - 1) if rows > 1 else '') + '\r' if frame else ''
            print(prefix + '\n'.join(output), end='' if ansi else '\n', flush=True)
            if ansi and frame < 35:
                time.sleep(.08)
        if ansi and rows > 1:
            print('\033[%dA' % (rows - 1), end='')
    finally:
        if ansi:
            print('\r\033[0m\033[?25h', end='', flush=True)
