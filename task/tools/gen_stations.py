#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""垣川市轨道交通线路图：站点数据与两张参考图的生成脚本。

固定随机种子合成 22 个站点的上车客流，并用同一份线网几何写出四个文件：

    02-inputs/stations.csv
    02-inputs/network.svg
    02-inputs/参考图-终态.svg
    03-reference/src/stations-data.js

用法：
    python tools/gen_stations.py              写到仓库内的固定位置
    python tools/gen_stations.py --out DIR    写到 DIR 下的同名相对路径（判定脚本复跑比对用）

重复运行，输出逐字节一致。城市、线路、站名与客流全部虚构，不含真实城市轨道数据。
"""
import argparse
import csv
import io
import json
import math
import random
from pathlib import Path

SEED = 11867
CITY = '垣川市'
VIEWBOX = (0, 0, 700, 570)
RADIUS_K = 1.2                       # 站点圆半径 = RADIUS_K × √boardings（用户单位）
TIER_EDGES = (40, 70, 100)           # 一档 <40；二档 40–69；三档 70–99；四档 ≥100
TIER_COLORS = ('#7a6ae0', '#9d8cf5', '#c5b8fc', '#f4f0ff')
TIER_NAMES = ('一档', '二档', '三档', '四档')
TIER_RANGES = ('低于 40', '40–69', '70–99', '100 及以上')
DASH_PAD = 30                        # 描边虚线周期比路径长度多出的余量（用户单位）
TRAIN_LAG = 26                       # 列车标记中心跟在描边头部后方这么多用户单位（起点处贴起点站）
DURATION_MS = 16000                  # 时间线全长（毫秒）
BOARDINGS_NORMAL = (14, 86)          # 普通站上车客流取值范围（含两端，千人次/日）
BOARDINGS_TRANSFER = (72, 126)       # 换乘站上车客流取值范围（含两端，千人次/日）
FONT_STACK = ('"PingFang SC","Microsoft YaHei","Noto Sans CJK SC",'
              '"Source Han Sans SC","Hiragino Sans GB",sans-serif')

BG = '#0d1b2e'
GRID = '#16263d'
INK = '#e7eef9'
RING = '#dfe7f5'

# 三条线路：L1 环线；L2、L3 穿城并与 L1 换乘，L2 与 L3 在市中心换乘。
# window 是这条线在全局进度 0–1 里的生长时间窗。
LINES = [
    {'id': 'L1', 'name': '垣环线', 'color': '#35d0e6', 'window': (0.0, 0.72), 'closed': True,
     'points': [(236, 84), (470, 84), (540, 154), (540, 360), (450, 450), (170, 450), (100, 380), (100, 174), (190, 84)]},
    {'id': 'L2', 'name': '砚川线', 'color': '#f7b733', 'window': (0.14, 0.86), 'closed': False,
     'points': [(40, 310), (100, 250), (210, 250), (270, 190), (390, 190), (450, 250), (540, 250), (600, 310), (644, 310)]},
    {'id': 'L3', 'name': '星槎线', 'color': '#ff6b5e', 'window': (0.28, 1.0), 'closed': False,
     'points': [(398, 16), (330, 84), (330, 320), (370, 360), (370, 500), (410, 540)]},
]

# (站名, ((线路, 站内序号), ...), x, y, 标签方位, 标签额外间距)
STATIONS = [
    ('垣北门', (('L1', 1),), 236, 84, 'N', 0),
    ('观星台', (('L1', 2), ('L3', 2)), 330, 84, 'NW', 0),
    ('青槐里', (('L1', 3),), 424, 84, 'N', 0),
    ('东垣渡', (('L1', 4), ('L2', 7)), 540, 250, 'E', 0),
    ('栖云坡', (('L1', 5),), 495, 405, 'E', 8),
    ('南薰门', (('L1', 6), ('L3', 6)), 370, 450, 'SW', 0),
    ('柳浪堤', (('L1', 7),), 284, 450, 'S', 0),
    ('芳甸口', (('L1', 8),), 198, 450, 'S', 0),
    ('望川台', (('L1', 9),), 135, 415, 'W', 2),
    ('西垣门', (('L1', 10),), 100, 330, 'E', 0),
    ('钟鼓巷', (('L1', 11), ('L2', 2)), 100, 250, 'NW', 0),
    ('拱辰门', (('L1', 12),), 145, 129, 'NW', 6),
    ('石桥驿', (('L2', 1),), 40, 310, 'S', 0),
    ('茶市口', (('L2', 3),), 170, 250, 'N', 0),
    ('斜街口', (('L2', 4),), 240, 220, 'SE', 0),
    ('垣心台', (('L2', 5), ('L3', 3)), 330, 190, 'NE', 0),
    ('瓷窑洼', (('L2', 6),), 420, 220, 'E', 8),
    ('青榆驿', (('L2', 8),), 644, 310, 'S', 0),
    ('北岭台', (('L3', 1),), 398, 16, 'E', 0),
    ('槐荫里', (('L3', 4),), 330, 270, 'W', 0),
    ('杏花坞', (('L3', 5),), 350, 340, 'W', 8),
    ('雁回渡', (('L3', 7),), 410, 540, 'E', 0),
]

CSV_FIELDS = ['station', 'lines', 'order', 'x', 'y', 'boardings']
OUTPUTS = {
    'csv': '02-inputs/stations.csv',
    'network': '02-inputs/network.svg',
    'final': '02-inputs/参考图-终态.svg',
    'data': '03-reference/src/stations-data.js',
}


def fmt(value):
    """数字转字符串：整数不带小数点，小数最多三位。"""
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return ('%.3f' % value).rstrip('0').rstrip('.')


def polyline(line):
    """路径顶点序列；闭合线在末尾补回起点。"""
    pts = list(line['points'])
    if line['closed']:
        pts.append(pts[0])
    return pts


def cumulative(pts):
    cum = [0.0]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.hypot(x1 - x0, y1 - y0))
    return cum


def path_data(line):
    parts = ['M%s %s' % (fmt(line['points'][0][0]), fmt(line['points'][0][1]))]
    for x, y in line['points'][1:]:
        parts.append('L%s %s' % (fmt(x), fmt(y)))
    if line['closed']:
        parts.append('Z')
    return ' '.join(parts)


def locate(pts, cum, x, y):
    """点在折线上的位置：返回 (沿路径距离, 垂直距离)。"""
    best = None
    for i in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        dx, dy = x1 - x0, y1 - y0
        seg = math.hypot(dx, dy)
        t = ((x - x0) * dx + (y - y0) * dy) / (seg * seg)
        t = min(1.0, max(0.0, t))
        d = math.hypot(x - (x0 + t * dx), y - (y0 + t * dy))
        if best is None or d < best[1] - 1e-12:
            best = (cum[i] + t * seg, d)
    return best


def tier_of(boardings):
    for i, edge in enumerate(TIER_EDGES):
        if boardings < edge:
            return i + 1
    return len(TIER_EDGES) + 1


def label_geometry(cx, cy, outer, side, gap):
    """站名标签的落点。outer 是站点最外圈半径（含换乘外环与描边）。"""
    if side == 'N':
        return cx, cy - outer - 6 - gap, 'middle'
    if side == 'S':
        return cx, cy + outer + 14 + gap, 'middle'
    if side == 'E':
        return cx + outer + 6 + gap, cy + 4.2, 'start'
    if side == 'W':
        return cx - outer - 6 - gap, cy + 4.2, 'end'
    k = 0.75 * outer + 3 + gap
    if side == 'NE':
        return cx + k, cy - 0.75 * outer - 4 - gap, 'start'
    if side == 'NW':
        return cx - k, cy - 0.75 * outer - 4 - gap, 'end'
    if side == 'SE':
        return cx + k, cy + 0.75 * outer + 13 + gap, 'start'
    if side == 'SW':
        return cx - k, cy + 0.75 * outer + 13 + gap, 'end'
    raise ValueError('未知标签方位：%s' % side)


def build_model():
    rng = random.Random(SEED)
    used = set()
    line_geo = {}
    for line in LINES:
        pts = polyline(line)
        line_geo[line['id']] = {'pts': pts, 'cum': cumulative(pts), 'length': cumulative(pts)[-1]}

    stations = []
    for index, (name, membership, x, y, side, gap) in enumerate(STATIONS, start=1):
        transfer = len(membership) > 1
        lo, hi = BOARDINGS_TRANSFER if transfer else BOARDINGS_NORMAL
        while True:
            boardings = rng.randint(lo, hi)
            if boardings not in used:
                used.add(boardings)
                break
        radius = round(RADIUS_K * math.sqrt(boardings), 2)
        dist = {}
        for line_id, _order in membership:
            along, off = locate(line_geo[line_id]['pts'], line_geo[line_id]['cum'], x, y)
            if off > 1e-6:
                raise ValueError('%s 不在 %s 的路径上（偏离 %g）' % (name, line_id, off))
            dist[line_id] = round(along, 3)
        outer = radius + (4.2 if transfer else 1.0)
        lx, ly, anchor = label_geometry(x, y, outer, side, gap)
        stations.append({
            'id': 'stop-%02d' % index,
            'station': name,
            'lines': [line_id for line_id, _ in membership],
            'order': [order for _, order in membership],
            'x': x,
            'y': y,
            'boardings': boardings,
            'tier': tier_of(boardings),
            'radius': radius,
            'transfer': transfer,
            'dist': dist,
            'label': {'x': round(lx, 2), 'y': round(ly, 2), 'anchor': anchor},
        })

    lines = []
    for line in LINES:
        lines.append({
            'id': line['id'],
            'name': line['name'],
            'color': line['color'],
            'window': [line['window'][0], line['window'][1]],
            'closed': line['closed'],
            'length': round(line_geo[line['id']]['length'], 3),
            'd': path_data(line),
            'points': [[x, y] for x, y in line['points']],
        })
    return {'lines': lines, 'stations': stations}


# ---------------------------------------------------------------- 文本输出

def render_csv(model):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(CSV_FIELDS)
    for st in model['stations']:
        writer.writerow([
            st['station'],
            '|'.join(st['lines']),
            '|'.join(str(o) for o in st['order']),
            st['x'],
            st['y'],
            st['boardings'],
        ])
    return buf.getvalue()


def render_data_js(model):
    out = [
        '/* %s轨道交通线路图 · 线网与站点数据' % CITY,
        ' * 由 tools/gen_stations.py 生成（固定种子 %d），请勿手改。' % SEED,
        ' * boardings：日均上车客流，单位千人次/日；radius = radiusK × √boardings。',
        ' * window：这条线在全局进度 0–1 里的生长时间窗。',
        ' */',
        'window.RAILMAP_DATA = {',
        '  "city": %s,' % json.dumps(CITY, ensure_ascii=False),
        '  "seed": %d,' % SEED,
        '  "duration": %d,' % DURATION_MS,
        '  "dashPad": %d,' % DASH_PAD,
        '  "trainLag": %d,' % TRAIN_LAG,
        '  "radiusK": %s,' % json.dumps(RADIUS_K),
        '  "tierEdges": %s,' % json.dumps(list(TIER_EDGES)),
        '  "viewBox": %s,' % json.dumps(list(VIEWBOX)),
        '  "lines": [',
    ]
    for i, line in enumerate(model['lines']):
        comma = ',' if i < len(model['lines']) - 1 else ''
        out.append('    %s%s' % (json.dumps(line, ensure_ascii=False), comma))
    out.append('  ],')
    out.append('  "stations": [')
    for i, st in enumerate(model['stations']):
        record = {k: st[k] for k in ('id', 'station', 'lines', 'order', 'x', 'y', 'boardings', 'tier', 'radius', 'dist', 'label')}
        comma = ',' if i < len(model['stations']) - 1 else ''
        out.append('    %s%s' % (json.dumps(record, ensure_ascii=False), comma))
    out.append('  ]')
    out.append('};')
    return '\n'.join(out) + '\n'


def svg_style():
    return [
        '    .bg { fill: %s; }' % BG,
        '    .grid { stroke: %s; stroke-width: 1; fill: none; }' % GRID,
        '    .line { fill: none; stroke-width: 6; stroke-linecap: round; stroke-linejoin: round; }',
        '    .stop-ring { fill: none; stroke: %s; stroke-width: 1.6; }' % RING,
        '    .stop-dot { stroke: %s; stroke-width: 2; }' % BG,
        '    .label { font-family: %s; font-size: 12px; fill: %s; paint-order: stroke; stroke: %s;'
        ' stroke-width: 3px; stroke-linejoin: round; }' % (FONT_STACK, INK, BG),
        '    .train-body { fill: #f4f7fb; stroke-width: 2; }',
        '    .legend-box { fill: #0a1524; stroke: #1d3150; stroke-width: 1; }',
        '    .legend-text { font-family: %s; font-size: 11px; fill: %s; }' % (FONT_STACK, INK),
        '    .legend-note { font-family: %s; font-size: 11px; fill: #8ea2bf; }' % FONT_STACK,
    ]


def svg_head(title, desc):
    w, h = VIEWBOX[2], VIEWBOX[3]
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img"'
        ' aria-labelledby="svg-title svg-desc">' % (w, h, w, h),
        '  <title id="svg-title">%s</title>' % title,
        '  <desc id="svg-desc">%s</desc>' % desc,
        '  <style>',
    ]
    out.extend(svg_style())
    out.extend([
        '  </style>',
        '  <defs>',
        '    <pattern id="grid-pattern" width="40" height="40" patternUnits="userSpaceOnUse">',
        '      <path class="grid" d="M40 0H0V40"/>',
        '    </pattern>',
        '  </defs>',
        '  <rect id="layer-grid" class="bg" x="0" y="0" width="%d" height="%d"/>' % (w, h),
        '  <rect id="layer-grid-lines" x="0" y="0" width="%d" height="%d" fill="url(#grid-pattern)"/>' % (w, h),
    ])
    return out


def svg_lines(model):
    out = ['  <g id="layer-lines">']
    for line in model['lines']:
        out.append('    <path id="line-%s" class="line" d="%s" stroke="%s"/>' % (line['id'], line['d'], line['color']))
    out.append('  </g>')
    return out


def svg_stops(model, final):
    out = ['  <g id="layer-stops">']
    for st in model['stations']:
        fill = TIER_COLORS[st['tier'] - 1] if final else BG
        stroke = BG if final else RING
        out.append('    <g id="%s" class="stop" data-station="%s" data-lines="%s" data-order="%s" data-tier="%d"'
                   ' data-boardings="%d">' % (st['id'], st['station'], '|'.join(st['lines']),
                                              '|'.join(str(o) for o in st['order']), st['tier'], st['boardings']))
        if st['transfer']:
            out.append('      <circle id="%s-ring" class="stop-ring" cx="%d" cy="%d" r="%s"/>'
                       % (st['id'], st['x'], st['y'], fmt(st['radius'] + 3.4)))
        out.append('      <circle id="%s-dot" class="stop-dot" cx="%d" cy="%d" r="%s" fill="%s" stroke="%s"/>'
                   % (st['id'], st['x'], st['y'], fmt(st['radius']), fill, stroke))
        out.append('    </g>')
    out.append('  </g>')
    return out


def svg_labels(model):
    out = ['  <g id="layer-labels">']
    for st in model['stations']:
        out.append('    <text id="label-%s" class="label" x="%s" y="%s" text-anchor="%s">%s</text>'
                   % (st['id'][-2:], fmt(st['label']['x']), fmt(st['label']['y']), st['label']['anchor'], st['station']))
    out.append('  </g>')
    return out


def final_train_pose(line):
    """终态时列车标记的位置与朝向：停在终点站前，中心距线路终点 TRAIN_LAG。"""
    pts = polyline(line)
    cum = cumulative(pts)
    target = cum[-1] - TRAIN_LAG
    for i in range(len(pts) - 1):
        if cum[i] <= target <= cum[i + 1]:
            t = (target - cum[i]) / (cum[i + 1] - cum[i])
            x = pts[i][0] + (pts[i + 1][0] - pts[i][0]) * t
            y = pts[i][1] + (pts[i + 1][1] - pts[i][1]) * t
            return x, y, math.degrees(math.atan2(pts[i + 1][1] - pts[i][1], pts[i + 1][0] - pts[i][0]))
    raise ValueError('列车位置落不到线路 %s 上' % line['id'])


def svg_trains(model):
    out = ['  <g id="layer-trains">']
    for line in model['lines']:
        x, y, angle = final_train_pose(line)
        out.append('    <g id="train-%s" class="train" transform="translate(%s %s) rotate(%s)">'
                   % (line['id'], fmt(x), fmt(y), fmt(angle)))
        out.append('      <rect class="train-body" x="-15" y="-6" width="30" height="12" rx="6" stroke="%s"/>'
                   % line['color'])
        out.append('      <rect class="train-window" x="5.5" y="-3" width="5" height="6" rx="2" fill="%s"/>'
                   % line['color'])
        out.append('    </g>')
    out.append('  </g>')
    return out


def svg_legend(model):
    out = ['  <g id="layer-legend" transform="translate(542 12)">',
           '    <rect class="legend-box" x="0" y="0" width="150" height="94" rx="6"/>',
           '    <text class="legend-note" x="10" y="17">上车客流分档（千人次/日）</text>']
    for i, (name, color, text) in enumerate(zip(TIER_NAMES, TIER_COLORS, TIER_RANGES)):
        cy = 34 + i * 17
        out.append('    <circle cx="16" cy="%d" r="5" fill="%s"/>' % (cy, color))
        out.append('    <text class="legend-text" x="28" y="%d">%s</text>' % (cy + 4, name))
        out.append('    <text class="legend-note" x="140" y="%d" text-anchor="end">%s</text>' % (cy + 4, text))
    out.append('  </g>')
    return out


def render_network_svg(model):
    out = svg_head('%s轨道交通线网图（自绘，虚构城市）' % CITY,
                   '三条线路与 22 个站点；站点圆半径按上车客流开方，空心圆为站点，双圈为换乘站。')
    out.extend(svg_lines(model))
    out.extend(svg_stops(model, final=False))
    out.extend(svg_labels(model))
    out.append('</svg>')
    return '\n'.join(out) + '\n'


def render_final_svg(model):
    out = svg_head('%s轨道交通线路图 · 终态参考图' % CITY,
                   '三条线路描边完成，22 个站点全部点亮并按上车客流分四档着色，列车标记停在终点站前。')
    out.extend(svg_lines(model))
    out.extend(svg_trains(model))
    out.extend(svg_stops(model, final=True))
    out.extend(svg_labels(model))
    out.extend(svg_legend(model))
    out.append('</svg>')
    return '\n'.join(out) + '\n'


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='\n')


def main():
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description='生成 %s 轨道交通线路图的站点数据与参考图' % CITY)
    parser.add_argument('--out', default=str(here.parent), help='输出根目录（默认是 task/）')
    args = parser.parse_args()
    root = Path(args.out)

    model = build_model()
    write_text(root / OUTPUTS['csv'], render_csv(model))
    write_text(root / OUTPUTS['network'], render_network_svg(model))
    write_text(root / OUTPUTS['final'], render_final_svg(model))
    write_text(root / OUTPUTS['data'], render_data_js(model))

    tiers = [0] * (len(TIER_EDGES) + 1)
    for st in model['stations']:
        tiers[st['tier'] - 1] += 1
    print('已写出 %d 个站点、%d 条线路；客流合计 %d；四档站点数 %s'
          % (len(model['stations']), len(model['lines']),
             sum(st['boardings'] for st in model['stations']), '/'.join(str(t) for t in tiers)))


if __name__ == '__main__':
    main()
