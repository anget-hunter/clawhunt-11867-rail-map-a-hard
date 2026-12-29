#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""垣川市轨道交通线路图 · 结构检查与判据自动判定。

    python 04-rubric/check.py            （在 task/ 目录下）
    python task/04-rubric/check.py       （在仓库根目录下）

先做结构检查（目录与文件、站点表、需求与判据的双向覆盖、来源与授权、选题一致、
生成脚本可复跑、参考图与数据一致），再用无头 Chromium 打开页面，逐条判定
04-rubric/rubric.md 里的 12 条判据。每条输出 pass / fail 与实测值。

退出码：全部通过 0；有一条不过 1；缺 Playwright 2。
输出是 UTF-8、LF 换行，只含相对 task/ 的路径，不含时间与端口，重复运行逐字节一致。
"""
import csv
import math
import re
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

HERE = Path(__file__).resolve().parent
TASK = HERE.parent
REPO = TASK.parent
REF = TASK / '03-reference'

CITY = '垣川市'
SCENE = '地图可视化'
KIND = 'Visual Coding SVG 与动画'
LEVEL = '困难'
LINE_IDS = ('L1', 'L2', 'L3')
LINE_NAMES = {'L1': '垣环线', 'L2': '砚川线', 'L3': '星槎线'}
WINDOWS = {'L1': (0.0, 0.72), 'L2': (0.14, 0.86), 'L3': (0.28, 1.0)}
TRAIN_LAG = 26.0
RADIUS_K = 1.2
TIER_EDGES = (40, 70, 100)
TIER_NAMES = ('一档', '二档', '三档', '四档')
STATION_COUNT = 22
VIEW_W, VIEW_H = 1024, 720
WIDE_W, WIDE_H = 1280, 720
TOL_PX = 1.0
BAND = 0.01
SVG_NS = '{http://www.w3.org/2000/svg}'

AUTHORIZATION = ('本单样本许可：授权委托方将本仓库的全部内容用于 AI 模型训练与评测，允许改写加工；'
                 '样本仅供委托方评测与训练，不转售、不再分发。')
SELF_MADE = '需求原文是自拟委托，不是真实委托脱敏。'

NAMED_FILES = [
    '01-brief/需求原文.md',
    '02-inputs/network.svg',
    '02-inputs/stations.csv',
    '02-inputs/参考图-终态.svg',
    '03-reference/index.html',
    '03-reference/src/stations-data.js',
    '03-reference/src/lines.js',
    '03-reference/src/stops.js',
    '03-reference/src/train.js',
    '03-reference/assets/style.css',
    '03-reference/README.md',
    '04-rubric/rubric.md',
    '04-rubric/check.py',
    '05-licenses/来源与授权.md',
    'tools/gen_stations.py',
]
GENERATED = [
    '02-inputs/stations.csv',
    '02-inputs/network.svg',
    '02-inputs/参考图-终态.svg',
    '03-reference/src/stations-data.js',
]
REQUIRED_DIRS = ['01-brief', '02-inputs', '03-reference', '04-rubric', '05-licenses', 'tools']


# ------------------------------------------------------------------ 小工具

def read_text(path):
    return path.read_text(encoding='utf-8')


def rel(path):
    return path.relative_to(TASK).as_posix()


JUNK_NAMES = {'.ds_store', 'thumbs.db', 'ehthumbs.db', 'desktop.ini'}
JUNK_DIRS = {'__pycache__', '.git', '.idea', '.vscode'}
JUNK_SUFFIXES = {'.pyc', '.pyo', '.bak', '.swp', '.swo', '.tmp', '.orig', '.rej'}


def is_junk(path):
    """系统或编辑器留下的杂文件：清点文件时不把它们算进去（名字不分大小写）。"""
    if any(part.lower() in JUNK_DIRS for part in path.relative_to(TASK).parts):
        return True
    name = path.name.lower()
    return name in JUNK_NAMES or name.endswith('~') or path.suffix.lower() in JUNK_SUFFIXES


def tier_of(boardings):
    for index, edge in enumerate(TIER_EDGES):
        if boardings < edge:
            return index + 1
    return len(TIER_EDGES) + 1


def hex_rgb(value):
    text = value.strip().lstrip('#')
    if len(text) == 3:
        text = ''.join(ch * 2 for ch in text)
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def luminance(rgb):
    def channel(value):
        v = value / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(first, second):
    a, b = luminance(first), luminance(second)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def lab(rgb):
    """sRGB 转 CIELAB（D65）。"""
    def linear(value):
        v = value / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (linear(v) for v in rgb)
    x = 0.4124564 * r + 0.3575761 * g + 0.1804375 * b
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = 0.0193339 * r + 0.1191920 * g + 0.9503041 * b

    def f(t):
        return t ** (1.0 / 3.0) if t > 216.0 / 24389.0 else (841.0 / 108.0) * t + 4.0 / 29.0

    fx, fy, fz = f(x / 0.95047), f(y), f(z / 1.08883)
    return 116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz)


def delta_e76(first, second):
    """两色的 CIELAB 色差 ΔE*ab（1976）。"""
    a, b = lab(first), lab(second)
    return math.sqrt(sum((p - q) ** 2 for p, q in zip(a, b)))


class Item:
    """一条判据的实测记录：若干子检查全过才算通过。"""

    def __init__(self):
        self.ok = True
        self.parts = []

    def check(self, condition, text):
        if not condition:
            self.ok = False
        self.parts.append(text if condition else '✗ ' + text)
        return self

    def note(self, text):
        self.parts.append(text)
        return self

    def result(self):
        return self.ok, '；'.join(self.parts)


class Report:
    """检查结果表：每行是 (组, 编号, 名称, 状态, 实测值)，状态为 PASS / FAIL / SKIP。"""

    def __init__(self):
        self.rows = []

    def add(self, group, code, name, ok, detail):
        status = 'SKIP' if ok is None else ('PASS' if ok else 'FAIL')
        self.rows.append((group, code, name, status, detail))

    def render(self):
        lines = []
        for group, title in (('S', '结构检查'), ('R', '判据检查')):
            rows = [row for row in self.rows if row[0] == group]
            lines.append('== %s ==' % title)
            for _group, code, name, status, detail in rows:
                lines.append('[%s] %s %s：%s' % (code, status, name, detail))
            lines.append('')
        summary = []
        for group, label in (('S', '结构'), ('R', '判据')):
            rows = [row for row in self.rows if row[0] == group]
            passed = sum(1 for row in rows if row[3] == 'PASS')
            skipped = sum(1 for row in rows if row[3] == 'SKIP')
            text = '%s %d/%d 通过' % (label, passed, len(rows))
            if skipped:
                text += '、%d 条跳过' % skipped
            summary.append(text)
        lines.append('== 汇总 ==')
        lines.append('；'.join(summary))
        lines.append('结果：全部通过' if all(row[3] != 'FAIL' for row in self.rows) else '结果：存在未通过项')
        return '\n'.join(lines) + '\n'


# ------------------------------------------------------------------ 数据模型（只用 02-inputs 现算）

class Station:
    def __init__(self, index, name, lines, order, x, y, boardings):
        self.index = index
        self.id = 'stop-%02d' % index
        self.name = name
        self.lines = lines
        self.order = order
        self.x = x
        self.y = y
        self.boardings = boardings
        self.tier = tier_of(boardings)
        self.dist = {}
        self.off = 0.0


class Line:
    def __init__(self, line_id, path_data):
        tokens = re.findall(r'[MLZ]|-?\d+(?:\.\d+)?', path_data)
        points = []
        closed = False
        i = 0
        while i < len(tokens):
            token = tokens[i]
            if token in ('M', 'L'):
                points.append((float(tokens[i + 1]), float(tokens[i + 2])))
                i += 3
            elif token == 'Z':
                closed = True
                i += 1
            else:
                raise ValueError('路径里有不认识的记号 %s' % token)
        if len(points) < 2:
            raise ValueError('%s 的路径点数不足' % line_id)
        self.id = line_id
        self.closed = closed
        self.pts = points + [points[0]] if closed else points
        self.cum = [0.0]
        for (x0, y0), (x1, y1) in zip(self.pts, self.pts[1:]):
            self.cum.append(self.cum[-1] + math.hypot(x1 - x0, y1 - y0))
        self.length = self.cum[-1]

    def locate(self, x, y):
        best = None
        for i in range(len(self.pts) - 1):
            (x0, y0), (x1, y1) = self.pts[i], self.pts[i + 1]
            dx, dy = x1 - x0, y1 - y0
            seg = math.hypot(dx, dy)
            t = min(1.0, max(0.0, ((x - x0) * dx + (y - y0) * dy) / (seg * seg)))
            off = math.hypot(x - (x0 + t * dx), y - (y0 + t * dy))
            if best is None or off < best[1] - 1e-12:
                best = (self.cum[i] + t * seg, off)
        return best

    def point_at(self, s):
        s = min(self.length, max(0.0, s))
        i = 0
        while i < len(self.pts) - 2 and s > self.cum[i + 1]:
            i += 1
        (x0, y0), (x1, y1) = self.pts[i], self.pts[i + 1]
        t = (s - self.cum[i]) / (self.cum[i + 1] - self.cum[i])
        return x0 + (x1 - x0) * t, y0 + (y1 - y0) * t


class Network:
    def __init__(self, stations, line_paths):
        self.stations = stations
        self.by_name = {st.name: st for st in stations}
        self.lines = {line_id: Line(line_id, line_paths[line_id]) for line_id in LINE_IDS}
        for st in stations:
            for line_id in st.lines:
                along, off = self.lines[line_id].locate(st.x, st.y)
                st.dist[line_id] = along
                st.off = max(st.off, off)

    def fraction(self, line_id, p, filt='ALL'):
        if filt == line_id:
            return min(1.0, max(0.0, p))
        w0, w1 = WINDOWS[line_id]
        return min(1.0, max(0.0, (p - w0) / (w1 - w0)))

    def train_s(self, line_id, p, filt='ALL'):
        return max(0.0, self.fraction(line_id, p, filt) * self.lines[line_id].length - TRAIN_LAG)

    def train(self, line_id, p, filt='ALL'):
        return self.lines[line_id].point_at(self.train_s(line_id, p, filt))

    def shown(self, filt):
        return {st.name for st in self.stations if filt == 'ALL' or filt in st.lines}

    def expected_lit(self, p, filt):
        """现算的已点亮站点集合；离描边头部不到 BAND 的站点算作不确定，不参与比对。"""
        lit = set()
        unsure = set()
        for st in self.stations:
            if filt != 'ALL' and filt not in st.lines:
                continue
            hits = []
            for line_id in st.lines:
                if filt != 'ALL' and line_id != filt:
                    continue
                f = self.fraction(line_id, p, filt)
                if f >= 1.0:
                    hits.append(1.0)
                elif f <= 0.0:
                    hits.append(-1.0)
                else:
                    hits.append(f * self.lines[line_id].length - st.dist[line_id])
            if any(abs(h) <= BAND for h in hits):
                unsure.add(st.name)
            elif any(h > BAND for h in hits):
                lit.add(st.name)
        return lit, unsure

    def panel(self, p, filt):
        lit, _unsure = self.expected_lit(p, filt)
        chosen = [st for st in self.stations if st.name in lit]
        total = sum(st.boardings for st in chosen)
        top = None
        for st in chosen:
            if top is None or st.boardings > top.boardings:
                top = st
        return {
            'line': '全部线路' if filt == 'ALL' else '%s %s' % (filt, LINE_NAMES[filt]),
            'count': len(chosen),
            'sum': total,
            'top': top.name if top else '—',
            'shown': len(self.shown(filt)),
        }

    def next_stations(self, lit):
        names = set()
        for line_id in LINE_IDS:
            ordered = sorted((st for st in self.stations if line_id in st.lines), key=lambda st: st.dist[line_id])
            for st in ordered:
                if st.name not in lit:
                    names.add(st.name)
                    break
        return names


def load_csv():
    with (TASK / '02-inputs' / 'stations.csv').open(encoding='utf-8', newline='') as fh:
        rows = list(csv.reader(fh))
    if not rows:
        raise ValueError('站点表是空文件')
    return rows[0], rows[1:]


def build_stations(body):
    stations = []
    for index, row in enumerate(body, start=1):
        if len(row) != 6:
            raise ValueError('第 %d 行字段数不是 6' % index)
        name, lines, order, x, y, boardings = row
        stations.append(Station(index, name, lines.split('|'), [int(v) for v in order.split('|')],
                                float(x), float(y), int(boardings)))
    return stations


def svg_stop_dots(root):
    dots = {}
    for group in root.iter(SVG_NS + 'g'):
        gid = group.get('id') or ''
        if not gid.startswith('stop-'):
            continue
        for circle in group.iter(SVG_NS + 'circle'):
            if (circle.get('id') or '') == gid + '-dot':
                dots[gid] = {
                    'cx': float(circle.get('cx')),
                    'cy': float(circle.get('cy')),
                    'r': float(circle.get('r')),
                    'fill': circle.get('fill'),
                    'stroke': circle.get('stroke'),
                }
    return dots


def svg_line_paths(root):
    paths = {}
    for path in root.iter(SVG_NS + 'path'):
        pid = path.get('id') or ''
        if pid.startswith('line-'):
            paths[pid[5:]] = path.get('d')
    return paths


# ------------------------------------------------------------------ 结构检查

def check_s01():
    present = [name for name in REQUIRED_DIRS if (TASK / name).is_dir()]
    return len(present) == len(REQUIRED_DIRS), '目录 %d/%d：%s' % (
        len(present), len(REQUIRED_DIRS), '、'.join(present))


def check_s02():
    missing = []
    for name in NAMED_FILES:
        path = TASK / name
        if not path.is_file() or path.stat().st_size == 0:
            missing.append(name)
    return not missing, '合同点名文件 %d/%d 齐全%s' % (
        len(NAMED_FILES) - len(missing), len(NAMED_FILES),
        '' if not missing else '；缺 ' + '、'.join(missing))


def check_s03(rows):
    header, body = rows
    item = Item()
    item.check(header == ['station', 'lines', 'order', 'x', 'y', 'boardings'], '表头 %s' % ','.join(header))
    item.check(len(body) == STATION_COUNT, '数据 %d 行' % len(body))
    names = [row[0] for row in body if row]
    item.check(len(set(names)) == len(names) and all(names), '站名 %d 个且不重复' % len(set(names)))
    per_line = {line_id: [] for line_id in LINE_IDS}
    transfers = 0
    aligned = True
    valid = True
    for row in body:
        if len(row) != 6:
            valid = False
            continue
        name, lines, order = row[0], row[1].split('|'), row[2].split('|')
        if len(lines) != len(order) or len(set(lines)) != len(lines) or any(v not in LINE_IDS for v in lines):
            aligned = False
            continue
        if len(lines) > 1:
            transfers += 1
        for line_id, value in zip(lines, order):
            try:
                per_line[line_id].append(int(value))
            except ValueError:
                valid = False
    item.check(valid and aligned, 'lines 与 order 用 | 逐线对齐')
    item.check(transfers >= 2, '换乘站 %d 个' % transfers)
    counts = []
    for line_id in LINE_IDS:
        orders = sorted(per_line[line_id])
        item.check(orders == list(range(1, len(orders) + 1)), '%s %d 站、order 1–%d 连续' % (line_id, len(orders), len(orders)))
        counts.append('%s %d 站' % (line_id, len(orders)))
    return item.result()


def parse_rubric(text):
    items = []
    group = None
    counts = {'视觉': 0, '功能': 0, '定量': 0}
    for line in text.splitlines():
        head = re.match(r'^## (视觉|功能|定量)（(\d+) 条）\s*$', line)
        if head:
            group = head.group(1)
            continue
        title = re.match(r'^### ([VFQ]\d+) (.+?)\s*$', line)
        if title:
            items.append({'code': title.group(1), 'title': title.group(2), 'group': group,
                          'reqs': [], 'method': False, 'pass_line': False})
            if group in counts:
                counts[group] += 1
            continue
        if not items:
            continue
        reqs = re.match(r'^- 对应需求：(.+)$', line)
        if reqs:
            items[-1]['reqs'] = re.findall(r'R\d+', reqs.group(1))
        elif re.match(r'^- 判定办法：\S', line):
            items[-1]['method'] = True
        elif re.match(r'^- 达标条件：是——\S', line):
            items[-1]['pass_line'] = True
    return items, counts


def check_s04(brief_text, rubric_text):
    brief_reqs = re.findall(r'^### (R\d+) ', brief_text, flags=re.M)
    items, counts = parse_rubric(rubric_text)
    item = Item()
    item.check(sorted(set(brief_reqs)) == ['R%d' % n for n in range(1, 8)], '需求原文 %d 条：%s' % (
        len(set(brief_reqs)), '、'.join(brief_reqs)))
    item.check(counts == {'视觉': 3, '功能': 6, '定量': 3},
               '判据 视觉 %d / 功能 %d / 定量 %d' % (counts['视觉'], counts['功能'], counts['定量']))
    covered = set()
    for entry in items:
        covered.update(entry['reqs'])
    item.check(covered == {'R%d' % n for n in range(1, 8)},
               'R1–R7 都被判据覆盖' if covered == {'R%d' % n for n in range(1, 8)}
               else '未被判据覆盖：%s' % '、'.join(sorted({'R%d' % n for n in range(1, 8)} - covered)))
    orphans = [entry['code'] for entry in items if not entry['reqs'] or any(r not in brief_reqs for r in entry['reqs'])]
    item.check(not orphans, '每条判据都对应到需求原文%s' % ('' if not orphans else '（不对应：%s）' % '、'.join(orphans)))
    incomplete = [entry['code'] for entry in items if not (entry['method'] and entry['pass_line'])]
    item.check(not incomplete, '每条判据都写了判定办法与是/否达标条件%s' % (
        '' if not incomplete else '（缺：%s）' % '、'.join(incomplete)))
    return item.result(), items


def check_s05():
    text = read_text(TASK / '05-licenses' / '来源与授权.md')
    files = sorted(path for name in ('02-inputs', '03-reference') for path in (TASK / name).rglob('*')
                   if path.is_file() and not is_junk(path))
    missing = [rel(path) for path in files if rel(path) not in text]
    item = Item()
    item.check(not missing, '02-inputs 与 03-reference 共 %d 个文件都有条目%s' % (
        len(files), '' if not missing else '（缺：%s）' % '、'.join(missing)))
    item.check(AUTHORIZATION in text, '授权段逐字在位')
    item.check(SELF_MADE in text, '自拟委托一句在位')
    return item.result()


def check_s06(brief_text, snap):
    match = re.search(r'场景：(.+?)｜题型：(.+?)｜难度：(\S+)', brief_text)
    item = Item()
    if not match:
        return item.check(False, '需求原文选题段缺场景/题型/难度').result()
    scene, kind, level = match.groups()
    segments = [part.strip() for part in snap['title'].split('·')]
    item.check((scene, kind, level) == (SCENE, KIND, LEVEL), '需求原文：%s / %s / %s' % (scene, kind, level))
    item.check(len(segments) == 4 and segments[1] == scene and segments[2] == kind and segments[3] == level
               and CITY in segments[0], '页面标题：%s' % snap['title'])
    item.check(all(word in snap['h1'] for word in (CITY, scene, kind, level)), '页面主标题含城市与三处字样')
    return item.result()


def check_s07():
    script = TASK / 'tools' / 'gen_stations.py'
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run([sys.executable, str(script), '--out', tmp], capture_output=True)
        if proc.returncode != 0:
            return False, '生成脚本退出码 %d' % proc.returncode
        same = 0
        for name in GENERATED:
            fresh = Path(tmp) / name
            if fresh.is_file() and fresh.read_bytes() == (TASK / name).read_bytes():
                same += 1
    return same == len(GENERATED), '重跑 tools/gen_stations.py，%d/%d 个生成文件逐字节一致' % (same, len(GENERATED))


def check_s08(net, snap):
    item = Item()
    net_root = ET.parse(TASK / '02-inputs' / 'network.svg').getroot()
    fin_root = ET.parse(TASK / '02-inputs' / '参考图-终态.svg').getroot()
    ids = {node.get('id') for node in net_root.iter() if node.get('id')}
    layers = ['layer-grid', 'layer-lines', 'layer-stops', 'layer-labels']
    item.check(all(name in ids for name in layers), 'network.svg 图层带 id（%s）' % '、'.join(layers))

    net_dots = svg_stop_dots(net_root)
    fin_dots = svg_stop_dots(fin_root)
    worst = 0.0
    complete = True
    for st in net.stations:
        for table in (net_dots, fin_dots):
            record = table.get(st.id)
            if record is None:
                complete = False
                continue
            worst = max(worst, abs(record['cx'] - st.x), abs(record['cy'] - st.y),
                        abs(record['r'] - RADIUS_K * math.sqrt(st.boardings)))
    item.check(complete and worst <= 0.01, '两张图的站点坐标与半径同 stations.csv 一致（最大偏差 %.3f）' % worst)

    net_paths = svg_line_paths(net_root)
    page_paths = {entry['id']: entry['d'] for entry in snap['lines']}
    same = True
    for line_id in LINE_IDS:
        try:
            same = same and net_paths.get(line_id) is not None and page_paths.get(line_id) is not None \
                and Line(line_id, net_paths[line_id]).pts == Line(line_id, page_paths[line_id]).pts
        except (ValueError, IndexError):
            same = False
    item.check(same, '三条线路走向与页面一致')

    worst_off = max(st.off for st in net.stations)
    item.check(worst_off <= 0.01, '每个站点都落在所属线路的路径上（最大偏离 %.3f）' % worst_off)

    tier_colors = {entry['tier']: tuple(entry['color']) for entry in snap['tiers']}
    bad = []
    for st in net.stations:
        record = fin_dots.get(st.id)
        if record is None or record['fill'] is None or hex_rgb(record['fill']) != tier_colors.get(st.tier):
            bad.append(st.name)
    item.check(not bad, '终态图 %d 个站点的着色与页面档位色一致%s' % (
        len(net.stations), '' if not bad else '（不一致：%s）' % '、'.join(bad)))
    return item.result()


def build_network():
    """只用 02-inputs 现算预期值：站点表 + network.svg 的线路路径。"""
    stations = build_stations(load_csv()[1])
    return Network(stations, svg_line_paths(ET.parse(TASK / '02-inputs' / 'network.svg').getroot()))


def build_network_and_check(snap):
    return check_s08(build_network(), snap)


def check_s09():
    path = REPO / '.gitattributes'
    if not path.is_file():
        return None, '未找到 .gitattributes（只下载了 task/），本条跳过'
    text = read_text(path)
    return text == '* text=auto eol=lf\n', '内容 %r' % text.strip()


def check_s10():
    text = read_text(REF / 'README.md')
    item = Item()
    item.check('python -m http.server 4173 --directory 03-reference' in text, '打开指令在位')
    item.check('python 04-rubric/check.py' in text, '判定指令在位')
    item.check('python tools/gen_stations.py' in text, '构建（数据生成）指令在位')
    item.check('railMap.seek' in text, '时间线接口说明在位')
    return item.result()


def check_s11():
    sources = [REF / 'index.html', REF / 'assets' / 'style.css'] + sorted((REF / 'src').glob('*.js'))
    hits = []
    for path in sources:
        text = read_text(path).replace('http://www.w3.org/2000/svg', '')
        if re.search(r'https?://', text):
            hits.append(rel(path) + ' 含外网地址')
        if re.search(r'<img\b|<canvas\b|createElement\(\s*[\'"]canvas|getContext\(|@import', text, flags=re.I):
            hits.append(rel(path) + ' 含 canvas/img/外部引入')
    item = Item()
    item.check(not hits, '页面源码 %d 个文件零外链、无 canvas 与 img%s' % (
        len(sources), '' if not hits else '；' + '；'.join(hits)))
    # 无头 Chromium 不请求 favicon，data: 图标声明只能静态核对。
    item.check('<link rel="icon" href="data:,">' in read_text(REF / 'index.html'), 'head 里声明了 data: 图标')
    return item.result()


def check_s12(brief_text):
    item = Item()
    item.check(re.search(r'L1[^0-9\n]*0–0\.72', brief_text) is not None, 'L1 时间窗 0–0.72')
    item.check(re.search(r'L2[^0-9\n]*0\.14–0\.86', brief_text) is not None, 'L2 时间窗 0.14–0.86')
    item.check(re.search(r'L3[^0-9\n]*0\.28–1(?![\d.])', brief_text) is not None, 'L3 时间窗 0.28–1')
    item.check('1.2 × √boardings' in brief_text, '半径系数 1.2')
    item.check('后方 26 个' in brief_text, '列车跟随 26')
    item.check('独占整条时间线' in brief_text, '单线筛选独占时间线')
    item.check('<40 一档；40–69 二档；70–99 三档；≥100 四档' in brief_text, '分档口径 40 / 70 / 100')
    return item.result()


# ------------------------------------------------------------------ 页面读取

SNAP = r"""() => {
  const svg = document.getElementById('map');
  const ctm = svg.getScreenCTM();
  const rectOf = (el) => { const r = el.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
  const rgb = (value) => {
    const m = String(value).match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const parts = m[1].split(',').map((v) => parseFloat(v));
    return [parts[0], parts[1], parts[2]];
  };
  const stops = Array.from(document.querySelectorAll('#layer-stops .stop')).map((g) => {
    const dot = g.querySelector('.stop-dot');
    let box = { x: 0, y: 0, width: 0, height: 0 };
    try { box = dot.getBBox(); } catch (e) {}
    const r = dot.getBoundingClientRect();
    const mx = box.x + box.width / 2;
    const my = box.y + box.height / 2;
    return {
      id: g.id,
      station: g.dataset.station,
      tier: Number(g.dataset.tier),
      lines: g.dataset.lines.split('|'),
      boardings: Number(g.dataset.boardings),
      display: getComputedStyle(g).display,
      lit: g.classList.contains('is-lit'),
      fill: rgb(getComputedStyle(dot).fill),
      radius: box.width / 2,
      rAttr: Number(dot.getAttribute('r')),
      screenX: ctm.a * mx + ctm.e,
      screenY: ctm.d * my + ctm.f,
      hitX: r.left + r.width / 2,
      hitY: r.top + r.height / 2
    };
  });
  const lines = Array.from(document.querySelectorAll('#layer-lines .line')).map((p) => ({
    id: p.id.replace('line-', ''),
    display: getComputedStyle(p.parentNode).display,
    stroke: rgb(getComputedStyle(p).stroke),
    offset: parseFloat(getComputedStyle(p).strokeDashoffset),
    dash: parseFloat(p.getAttribute('stroke-dasharray')),
    d: p.getAttribute('d')
  }));
  const trains = Array.from(document.querySelectorAll('#layer-trains .train')).map((g) => {
    const m = getComputedStyle(g).transform.match(/matrix\(([^)]+)\)/);
    const v = m ? m[1].split(',').map((v2) => parseFloat(v2)) : [1, 0, 0, 1, 0, 0];
    return { id: g.id.replace('train-', ''), display: getComputedStyle(g).display, x: v[4], y: v[5] };
  });
  const labels = Array.from(document.querySelectorAll('#layer-stops .stop-label')).map((t) => {
    const r = t.getBoundingClientRect();
    return { station: t.parentNode.dataset.station, rect: [r.left, r.top, r.right, r.bottom],
             font: parseFloat(getComputedStyle(t).fontSize) };
  });
  const tiers = Array.from(document.querySelectorAll('.legend-tiers li')).map((li) => ({
    tier: Number(li.dataset.tier),
    color: rgb(getComputedStyle(li.querySelector('.swatch-tier')).backgroundColor),
    text: li.textContent
  }));
  const text = (id) => document.getElementById(id).textContent;
  const dots = Array.from(document.querySelectorAll('#layer-stops .stop-dot'));
  return {
    title: document.title,
    h1: document.querySelector('h1').textContent,
    progress: window.railMap.progress,
    playing: window.railMap.playing,
    filter: window.railMap.filter,
    slider: Number(document.getElementById('progress').value),
    scale: ctm.a,
    originX: ctm.e,
    originY: ctm.f,
    svgRect: rectOf(svg),
    panelRect: rectOf(document.getElementById('panel')),
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
    innerHeight: window.innerHeight,
    bg: rgb(getComputedStyle(document.querySelector('.map-card')).backgroundColor),
    counts: {
      canvas: document.querySelectorAll('canvas').length,
      img: document.querySelectorAll('img').length,
      svg: document.querySelectorAll('svg').length,
      dots: dots.length,
      dotCircles: dots.filter((c) => c.tagName.toLowerCase() === 'circle').length
    },
    stops: stops,
    lines: lines,
    trains: trains,
    labels: labels,
    tiers: tiers,
    panel: { line: text('read-line'), count: text('read-count'), total: text('read-total'),
             sum: text('read-sum'), top: text('read-top') },
    readouts: ['read-line', 'read-count', 'read-sum', 'read-top'].map((id) => rectOf(document.getElementById(id))),
    tip: { hidden: document.getElementById('tip').hidden, text: document.getElementById('tip').textContent }
  };
}"""


class PageLog:
    def __init__(self):
        self.console = []
        self.errors = []
        self.requests = []


class QuietHandler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml'}

    def log_message(self, *args):
        pass


def open_page(browser, url, width, height):
    context = browser.new_context(viewport={'width': width, 'height': height})
    page = context.new_page()
    log = PageLog()
    page.on('console', lambda msg: log.console.append(msg.text) if msg.type == 'error' else None)
    page.on('pageerror', lambda exc: log.errors.append(str(exc)))
    page.on('request', lambda req: log.requests.append(req.url))
    page.goto(url)
    page.wait_for_function('window.railMap && window.railMap.ready === true')
    return context, page, log


def file_path_of(url):
    raw = unquote(urlparse(url).path)
    if sys.platform == 'win32' and re.match(r'^/[A-Za-z]:', raw):
        raw = raw[1:]
    return Path(raw).resolve()


def is_local(url, base):
    if url.startswith(('data:', 'about:', 'blob:')):
        return True
    if base is None:
        if urlparse(url).scheme != 'file':
            return False
        root = REF.resolve()
        path = file_path_of(url)
        return path == root or root in path.parents
    return url.startswith(base)


def seek(page, progress):
    page.evaluate('(p) => window.railMap.seek(p)', progress)


def snapshot(page):
    return page.evaluate(SNAP)


def wait_until(page, expression, timeout_ms):
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if page.evaluate(expression):
            return True
        page.wait_for_timeout(30)
    return False


def lit_set(snap):
    return {entry['station'] for entry in snap['stops'] if entry['lit']}


def shown_set(snap):
    return {entry['station'] for entry in snap['stops'] if entry['display'] != 'none'}


def panel_matches(snap, expected):
    panel = snap['panel']
    return (panel['line'] == expected['line'] and panel['count'] == str(expected['count'])
            and panel['sum'] == str(expected['sum']) and panel['top'] == expected['top']
            and panel['total'] == '/ %d 站' % expected['shown'])


def offset_error(snap, net, progress, filt='ALL'):
    return max(abs(entry['offset'] - entry['dash'] * (1.0 - net.fraction(entry['id'], progress, filt)))
               for entry in snap['lines'])


def train_error(snap, net, progress, filt='ALL'):
    worst = 0.0
    for entry in snap['trains']:
        x, y = net.train(entry['id'], progress, filt)
        worst = max(worst, math.hypot(entry['x'] - x, entry['y'] - y))
    return worst


def trains_close(first, second, tolerance=0.01):
    return all(math.hypot(a['x'] - b['x'], a['y'] - b['y']) <= tolerance
               for a, b in zip(first['trains'], second['trains']))


# 在页面内部播放到条件成立的那一帧再暂停：暂停点只取决于时间线，不取决于机器快慢。
PLAY_UNTIL_PROGRESS = """(target) => new Promise((resolve) => {
  window.railMap.play();
  const tick = () => {
    if (window.railMap.progress >= target) { window.railMap.pause(); resolve(); } else { requestAnimationFrame(tick); }
  };
  requestAnimationFrame(tick);
})"""

PLAY_UNTIL_MORE_LIT = """(count) => new Promise((resolve) => {
  window.railMap.play();
  const tick = () => {
    if (document.querySelectorAll('#layer-stops .stop.is-lit').length > count) {
      window.railMap.pause(); resolve();
    } else { requestAnimationFrame(tick); }
  };
  requestAnimationFrame(tick);
})"""


# ------------------------------------------------------------------ 判据

def check_v1(snap):
    left, top, right, bottom = snap['svgRect']
    pleft, ptop, pright, pbottom = snap['panelRect']
    width, height = snap['innerWidth'], snap['innerHeight']
    inside = (left >= 0 and top >= 0 and right <= width and bottom <= height
              and pleft >= 0 and ptop >= 0 and pright <= width and pbottom <= height)
    disjoint = right <= pleft or pright <= left or bottom <= ptop or pbottom <= top
    no_scroll = snap['scrollWidth'] <= width
    map_w, map_h = right - left, bottom - top
    panel_w, panel_h = pright - pleft, pbottom - ptop
    sized = map_w >= 300 and map_h >= 300 and panel_w >= 200 and panel_h >= 300
    readable = all(rect[0] >= pleft and rect[1] >= ptop and rect[2] <= pright and rect[3] <= pbottom
                   and rect[3] > rect[1] for rect in snap['readouts'])
    item = Item()
    item.check(inside, '视口 %d×%d：线路图 [%.0f,%.0f]–[%.0f,%.0f]、读数面板 [%.0f,%.0f]–[%.0f,%.0f] 都在视口内'
               % (width, height, left, top, right, bottom, pleft, ptop, pright, pbottom))
    item.check(disjoint, '两个包围盒不相交')
    item.check(no_scroll, 'scrollWidth=%d（无横向滚动条）' % snap['scrollWidth'])
    item.check(sized and readable, '线路图 %.0f×%.0f、读数面板 %.0f×%.0f，四项读数都在面板内' % (
        map_w, map_h, panel_w, panel_h))
    return item.result()


def check_v2(snap):
    item = Item()
    line_colors = [tuple(entry['stroke']) for entry in snap['lines']]
    tier_colors = [tuple(entry['color']) for entry in sorted(snap['tiers'], key=lambda e: e['tier'])]
    bg = tuple(snap['bg'])
    item.check(len(set(line_colors)) == 3 and len(set(tier_colors)) == 4, '三线三色、四档四色各不相同')
    line_contrast = [contrast(color, bg) for color in line_colors]
    tier_contrast = [contrast(color, bg) for color in tier_colors]
    item.check(min(line_contrast + tier_contrast) >= 3.0,
               '对底色的对比度 线路 %.2f / %.2f / %.2f，档位 %.2f / %.2f / %.2f / %.2f（门槛 3）'
               % (*line_contrast, *tier_contrast))
    adjacent = [delta_e76(tier_colors[i], tier_colors[i + 1]) for i in range(len(tier_colors) - 1)]
    item.check(len(adjacent) == 3 and min(adjacent) >= 10.0,
               '相邻两档 ΔE76 %s（门槛 10）' % ' / '.join('%.1f' % value for value in adjacent))
    return item.result()


def check_v3(snap):
    item = Item()
    labels = snap['labels']
    left, top, right, bottom = snap['svgRect']
    worst = float('inf')
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            a, b = labels[i]['rect'], labels[j]['rect']
            gap = max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3])
            worst = min(worst, gap)
    font = min(entry['font'] for entry in labels) * snap['scale']
    inside = all(entry['rect'][0] >= left and entry['rect'][1] >= top
                 and entry['rect'][2] <= right and entry['rect'][3] <= bottom for entry in labels)
    item.check(len(labels) == STATION_COUNT and worst > 0,
               '视口 %d×%d：%d 个标签、%d 对，最小间距 %.1f px'
               % (snap['innerWidth'], snap['innerHeight'], len(labels), len(labels) * (len(labels) - 1) // 2, worst))
    item.check(inside, '标签都落在线路图内')
    item.check(font >= 11.0, '最小字号 %.1f px' % font)
    return item.result()


def check_f1(file_log, http_log, http_snap, base):
    item = Item()
    for label, log, base_url, snap in (('file://', file_log, None, None), ('本地服务', http_log, base, http_snap)):
        outside = [url for url in log.requests if not is_local(url, base_url)]
        item.check(not log.console and not log.errors and not outside,
                   '%s：console error %d、未捕获异常 %d、非本地请求 %d'
                   % (label, len(log.console), len(log.errors), len(outside)))
    counts = http_snap['counts']
    item.check(counts['canvas'] == 0 and counts['img'] == 0 and counts['dots'] == STATION_COUNT
               and counts['dotCircles'] == STATION_COUNT and counts['svg'] >= 1,
               '页面里 canvas %d 个、img %d 个；%d 个站点圆都是 <circle>' % (
                   counts['canvas'], counts['img'], counts['dotCircles']))
    return item.result()


def check_f2(page, net):
    item = Item()
    for label, progress in (('中途 25%', 0.25), ('中途 50%', 0.5), ('中途 75%', 0.75), ('终态 100%', 1.0)):
        seek(page, progress)
        snap = snapshot(page)
        expected, unsure = net.expected_lit(progress, 'ALL')
        got = lit_set(snap)
        item.check(not unsure and got == expected, '%s：点亮 %d 站（现算 %d）' % (label, len(got), len(expected)))
        off_err = offset_error(snap, net, progress)
        train_err = train_error(snap, net, progress)
        item.check(off_err <= TOL_PX, '描边偏移最大偏差 %.2f px' % off_err)
        item.check(train_err <= TOL_PX, '列车位置最大偏差 %.2f px' % train_err)
        item.check(panel_matches(snap, net.panel(progress, 'ALL')), '面板 %s / %s / %s / %s' % (
            snap['panel']['line'], snap['panel']['count'], snap['panel']['sum'], snap['panel']['top']))
        if progress == 1.0:
            item.check(len(got) == STATION_COUNT and all(entry['offset'] == 0 for entry in snap['lines']),
                       '22 站全亮、三线描边偏移为 0')
    return item.result()


def check_f3(page, net):
    item = Item()
    seek(page, 0.5)
    page.evaluate(PLAY_UNTIL_PROGRESS, 0.506)
    paused = snapshot(page)
    lit_paused = lit_set(paused)
    page.wait_for_timeout(300)
    later = snapshot(page)
    item.check(not paused['playing'] and lit_set(later) == lit_paused and trains_close(later, paused)
               and later['progress'] == paused['progress'],
               '生长中途暂停：点亮 %d 站，0.3 秒后仍为 %d 站、进度不变、列车不动'
               % (len(lit_paused), len(lit_set(later))))

    page.evaluate(PLAY_UNTIL_MORE_LIT, len(lit_paused))
    resumed = snapshot(page)
    lit_now = lit_set(resumed)
    fresh = lit_now - lit_paused
    progress = resumed['progress']
    expected, unsure = net.expected_lit(progress, 'ALL')
    nexts = net.next_stations(lit_paused)
    item.check(not resumed['playing'] and (lit_now - unsure) == (expected - unsure) and fresh and fresh <= nexts
               and lit_paused <= lit_now,
               '续播后新点亮 %s（暂停时各线的下一个站点：%s），原有 %d 站未熄灭'
               % ('、'.join(sorted(fresh)) or '无', '、'.join(sorted(nexts)), len(lit_paused)))
    moved = all(net.train_s(line_id, progress) > net.train_s(line_id, paused['progress']) for line_id in LINE_IDS)
    item.check(moved, '三列车都比暂停时更靠前')
    return item.result()


def check_f4(page, net):
    item = Item()
    seek(page, 1.0)
    transfers = [st for st in net.stations if len(st.lines) > 1]
    for filt in ('L1', 'L2', 'L3', 'ALL'):
        selector = '.filter-btn[data-filter="%s"]' % filt
        page.click(selector)
        snap = snapshot(page)
        shown = shown_set(snap)
        expected = net.shown(filt)
        expected_lines = set(LINE_IDS) if filt == 'ALL' else {filt}
        lines_shown = {entry['id'] for entry in snap['lines'] if entry['display'] != 'none'}
        trains_shown = {entry['id'] for entry in snap['trains'] if entry['display'] != 'none'}
        pressed = page.get_attribute(selector, 'aria-pressed') == 'true'
        item.check(pressed and shown == expected and lit_set(snap) == expected and lines_shown == expected_lines
                   and trains_shown == expected_lines and panel_matches(snap, net.panel(1.0, filt)),
                   '%s：显示 %d 站（其中换乘站 %d 个）、线路与列车 %d 条，面板 %s / %s / %s / %s'
                   % (filt, len(shown), sum(1 for st in transfers if st.name in shown), len(lines_shown),
                      snap['panel']['line'], snap['panel']['count'], snap['panel']['sum'], snap['panel']['top']))
    for filt, progress in (('L1', 0.3), ('L3', 0.5)):
        page.click('.filter-btn[data-filter="%s"]' % filt)
        seek(page, progress)
        snap = snapshot(page)
        expected, unsure = net.expected_lit(progress, filt)
        off_err = offset_error(snap, net, progress, filt)
        train_err = train_error(snap, net, progress, filt)
        item.check(not unsure and lit_set(snap) == expected and panel_matches(snap, net.panel(progress, filt))
                   and off_err <= TOL_PX and train_err <= TOL_PX,
                   '%s 在 %d%%（单线独占时间线）：描边 %d%%、点亮 %d 站（现算 %d）、列车偏差 %.2f px，面板 %s / %s / %s / %s'
                   % (filt, round(progress * 100), round(net.fraction(filt, progress, filt) * 100),
                      len(lit_set(snap)), len(expected), train_err,
                      snap['panel']['line'], snap['panel']['count'], snap['panel']['sum'], snap['panel']['top']))
    page.click('.filter-btn[data-filter="ALL"]')
    return item.result()


def check_f5(page, net):
    item = Item()
    seek(page, 0.2)
    locator = page.locator('#progress')
    box = locator.bounding_box()
    thumb = 16.0

    def x_of(value):
        return box['x'] + thumb / 2 + (box['width'] - thumb) * value / 1000.0

    y = box['y'] + box['height'] / 2

    def drag(target):
        page.mouse.move(x_of(int(locator.input_value())), y)
        page.mouse.down()
        page.mouse.move(x_of(target), y, steps=12)
        page.mouse.up()
        page.wait_for_timeout(80)
        return int(locator.input_value())

    for target, low, high in ((700, 680, 720), (300, 280, 320)):
        value = drag(target)
        snap = snapshot(page)
        progress = snap['progress']
        expected, unsure = net.expected_lit(progress, 'ALL')
        off_err = offset_error(snap, net, progress)
        item.check(low <= value <= high and abs(progress - value / 1000.0) <= 1e-9 and not unsure
                   and lit_set(snap) == expected and off_err <= TOL_PX,
                   '拖到 %d%%：进度条 %d‰、时间线 %.3f，点亮 %d 站（现算 %d），描边偏移最大偏差 %.2f px'
                   % (target // 10, value, progress, len(lit_set(snap)), len(expected), off_err))
    return item.result()


def check_f6(page, net):
    item = Item()
    seek(page, 1.0)
    snap = snapshot(page)
    target = next(st for st in net.stations if len(st.lines) > 1)
    entry = next(e for e in snap['stops'] if e['station'] == target.name)
    page.mouse.move(entry['hitX'], entry['hitY'])
    shown = wait_until(page, "!document.getElementById('tip').hidden", 3000)
    tip = page.evaluate("() => ({ hidden: document.getElementById('tip').hidden, text: document.getElementById('tip').textContent })")
    needed = [target.name] + target.lines + [str(target.boardings), TIER_NAMES[target.tier - 1]]
    item.check(shown and not tip['hidden'] and all(word in tip['text'] for word in needed),
               '悬停 %s：提示框%s，文字「%s」' % (target.name, '可见' if not tip['hidden'] else '不可见', tip['text']))
    page.mouse.move(4, 4)
    hidden = wait_until(page, "document.getElementById('tip').hidden", 3000)
    item.check(hidden, '移开后提示框隐藏')
    return item.result()


def check_q1(snap, net):
    item = Item()
    worst_radius = 0.0
    worst_center = 0.0
    for entry in snap['stops']:
        st = net.by_name.get(entry['station'])
        if st is None:
            return item.check(False, '页面里有站点表没有的站点 %s' % entry['station']).result()
        expected = RADIUS_K * math.sqrt(st.boardings)
        worst_radius = max(worst_radius, abs(entry['radius'] - expected) * snap['scale'],
                           abs(entry['rAttr'] - expected) * snap['scale'])
        worst_center = max(worst_center,
                           math.hypot(entry['screenX'] - (snap['originX'] + snap['scale'] * st.x),
                                      entry['screenY'] - (snap['originY'] + snap['scale'] * st.y)))
    item.check(len(snap['stops']) == STATION_COUNT and worst_radius <= TOL_PX,
               '%d 个站点：半径与 1.2×√boardings 的最大偏差 %.3f px' % (len(snap['stops']), worst_radius))
    item.check(worst_center <= TOL_PX, '圆心与 stations.csv 坐标的最大偏差 %.3f px' % worst_center)
    return item.result()


def check_q2(page, net):
    item = Item()
    for label, filt, progress in (('全部·终态', 'ALL', 1.0), ('L2·终态', 'L2', 1.0), ('L1·50%', 'L1', 0.5)):
        page.click('.filter-btn[data-filter="%s"]' % filt)
        seek(page, progress)
        snap = snapshot(page)
        expected = net.panel(progress, filt)
        item.check(snap['panel']['sum'] == str(expected['sum']),
                   '%s：面板合计 %s，现算 %d' % (label, snap['panel']['sum'], expected['sum']))
    page.click('.filter-btn[data-filter="ALL"]')
    return item.result()


def check_q3(page, net):
    item = Item()
    seek(page, 1.0)
    snap = snapshot(page)
    tiers = {entry['tier']: entry for entry in snap['tiers']}
    bad = []
    counts = [0, 0, 0, 0]
    for entry in snap['stops']:
        st = net.by_name.get(entry['station'])
        if st is None or st.tier not in tiers or tuple(entry['fill']) != tuple(tiers[st.tier]['color']):
            bad.append(entry['station'])
        else:
            counts[st.tier - 1] += 1
    item.check(not bad and len(snap['stops']) == STATION_COUNT, '终态 %d 个站点的填充色与现算档位一致%s' % (
        len(snap['stops']), '' if not bad else '（不一致：%s）' % '、'.join(bad)))
    item.check(all(count > 0 for count in counts), '四档站点数 %d / %d / %d / %d' % tuple(counts))
    ranges = ['40' in tiers[1]['text'], '40' in tiers[2]['text'] and '69' in tiers[2]['text'],
              '70' in tiers[3]['text'] and '99' in tiers[3]['text'], '100' in tiers[4]['text']]
    item.check(all(ranges), '图例写明分档口径 40 / 70 / 100')
    seek(page, 0.0)
    start = snapshot(page)
    colors = {tuple(entry['color']) for entry in snap['tiers']}
    item.check(not any(tuple(entry['fill']) in colors for entry in start['stops'])
               and start['panel']['count'] == '0' and start['panel']['sum'] == '0' and start['panel']['top'] == '—',
               '进度 0%%：没有站点带档位色，面板 %s / %s / %s' % (
                   start['panel']['count'], start['panel']['sum'], start['panel']['top']))
    return item.result()


# ------------------------------------------------------------------ 主流程

def run_check(report, group, code, name, func, *args):
    """跑一条检查；任何出错都记成这一条不过，脚本继续往下跑。返回 None 表示这一条跳过。"""
    try:
        ok, detail = func(*args)
    except Exception as exc:  # noqa: BLE001
        ok, detail = False, '判定时出错：%s: %s' % (type(exc).__name__, exc)
    report.add(group, code, name, ok, detail)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', newline='\n')
        except (AttributeError, ValueError):
            pass

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('无法判定：未安装 Playwright。请先执行 pip install playwright 与 playwright install chromium。')
        return 2

    report = Report()
    try:
        brief_text = read_text(TASK / '01-brief' / '需求原文.md')
        rubric_text = read_text(TASK / '04-rubric' / 'rubric.md')
    except OSError:
        brief_text = rubric_text = ''

    run_check(report, 'S', 'S01', '四个部分与辅助目录齐全', check_s01)
    run_check(report, 'S', 'S02', '合同点名文件齐全', check_s02)
    run_check(report, 'S', 'S03', '站点表 22 行、一站一行', lambda: check_s03(load_csv()))

    rubric_items = []
    try:
        (ok, detail), rubric_items = check_s04(brief_text, rubric_text)
    except Exception as exc:  # noqa: BLE001
        ok, detail = False, '判定时出错：%s: %s' % (type(exc).__name__, exc)
    report.add('S', 'S04', 'R1–R7 与 rubric.md 双向覆盖', ok, detail)
    run_check(report, 'S', 'S05', '来源与授权逐文件有条目', check_s05)
    run_check(report, 'S', 'S07', '生成脚本可复跑', check_s07)
    run_check(report, 'S', 'S09', '.gitattributes', check_s09)
    run_check(report, 'S', 'S10', 'README 写明打开、构建、判定', check_s10)
    run_check(report, 'S', 'S11', '页面源码零外链、无 canvas 与 img', check_s11)
    run_check(report, 'S', 'S12', '需求原文写明的模型参数', lambda: check_s12(brief_text))

    titles = {entry['code']: entry['title'] for entry in rubric_items}
    rubric_order = ['V1', 'V2', 'V3', 'F1', 'F2', 'F3', 'F4', 'F5', 'F6', 'Q1', 'Q2', 'Q3']
    reason = '页面阶段没有跑完'
    server = None
    try:
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(REF)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = 'http://127.0.0.1:%d/' % server.server_address[1]
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                file_ctx, page, file_log = open_page(browser, (REF / 'index.html').as_uri(), VIEW_W, VIEW_H)
                http_ctx, http_page, http_log = open_page(browser, base + 'index.html', VIEW_W, VIEW_H)
                seek(http_page, 1.0)
                http_snap = snapshot(http_page)
                http_ctx.close()

                run_check(report, 'S', 'S06', '选题段与页面标题一致', check_s06, brief_text, http_snap)
                run_check(report, 'S', 'S08', '参考图与数据表、页面一致', build_network_and_check, http_snap)
                net = build_network()

                seek(page, 1.0)
                final = snapshot(page)
                run_check(report, 'R', 'V1', titles.get('V1', 'V1'), check_v1, final)
                run_check(report, 'R', 'V2', titles.get('V2', 'V2'), check_v2, final)
                page.set_viewport_size({'width': WIDE_W, 'height': WIDE_H})
                wide = snapshot(page)
                page.set_viewport_size({'width': VIEW_W, 'height': VIEW_H})
                run_check(report, 'R', 'V3', titles.get('V3', 'V3'), check_v3, wide)
                run_check(report, 'R', 'F1', titles.get('F1', 'F1'), check_f1, file_log, http_log, http_snap, base)
                run_check(report, 'R', 'F2', titles.get('F2', 'F2'), check_f2, page, net)
                run_check(report, 'R', 'F3', titles.get('F3', 'F3'), check_f3, page, net)
                run_check(report, 'R', 'F4', titles.get('F4', 'F4'), check_f4, page, net)
                run_check(report, 'R', 'F5', titles.get('F5', 'F5'), check_f5, page, net)
                run_check(report, 'R', 'F6', titles.get('F6', 'F6'), check_f6, page, net)
                seek(page, 1.0)
                final = snapshot(page)
                run_check(report, 'R', 'Q1', titles.get('Q1', 'Q1'), check_q1, final, net)
                run_check(report, 'R', 'Q2', titles.get('Q2', 'Q2'), check_q2, page, net)
                run_check(report, 'R', 'Q3', titles.get('Q3', 'Q3'), check_q3, page, net)
                file_ctx.close()
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001
        reason = '页面阶段中断：%s: %s' % (type(exc).__name__, exc)
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()

    done = {row[1] for row in report.rows}
    for code, name in (('S06', '选题段与页面标题一致'), ('S08', '参考图与数据表、页面一致')):
        if code not in done:
            report.add('S', code, name, False, reason)
    for code in rubric_order:
        if code not in done:
            report.add('R', code, titles.get(code, code), False, reason)

    order = {code: index for index, code in enumerate(rubric_order)}
    report.rows.sort(key=lambda row: (0 if row[0] == 'S' else 1, row[1] if row[0] == 'S' else order.get(row[1], 99)))
    sys.stdout.write(report.render())
    return 0 if all(row[3] != 'FAIL' for row in report.rows) else 1


if __name__ == '__main__':
    sys.exit(main())
