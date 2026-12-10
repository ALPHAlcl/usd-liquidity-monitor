#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓美联储点阵图的「逐点分布」（官方 SEP PDF 里的 Figure 2）。

为什么单独一个脚本：点阵分布是 PDF 里的矢量圆点，需要 PyMuPDF 渲染/解析，
而主监控 liqmon.py 要保持纯 stdlib（CI 也能跑）。所以这里抓完写成
liq-dots.json，主程序只读文件。

用法：
  python3 fetch_sep.py            # 抓最新 SEP 的逐点分布 → liq-dots.json
  python3 fetch_sep.py --check    # 只打印，不写文件

依赖：pip install pymupdf（仅此脚本需要；没装会优雅退出，主程序用旧的 dots 文件）
"""
import json
import os
import re
import sys
import urllib.request

DIR = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get('LIQ_DATA_DIR') or DIR
OUT = os.path.join(DATA, 'liq-dots.json')
CAL = 'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm'
YEARS = ('2026', '2027', '2028', '2029', 'longer')


def get(url, ua='Mozilla/5.0'):
    req = urllib.request.Request(url, headers={'User-Agent': ua})
    return urllib.request.urlopen(req, timeout=30).read()


def latest_sep():
    h = get(CAL).decode('utf-8', 'replace')
    ds = re.findall(r'fomcprojtabl(\d{8})\.pdf', h) or re.findall(r'fomcprojtabl(\d{8})\.htm', h)
    if not ds:
        raise SystemExit('找不到 SEP 链接')
    d = max(ds)
    return d, 'https://www.federalreserve.gov/monetarypolicy/files/fomcprojtabl%s.pdf' % d


def extract(pdf_path, page_index=3):
    import fitz
    doc = fitz.open(pdf_path)
    p = doc[page_index]
    # 用右侧刻度标签标定 y→利率（比数网格线可靠）
    ticks = {}
    for w in p.get_text('words'):
        if w[0] > 500 and w[4].replace('.', '', 1).isdigit():
            ticks[w[4]] = (w[1] + w[3]) / 2
    if len(ticks) < 8:
        raise SystemExit('刻度识别失败')
    ys = list(ticks.values())
    rs = [float(k) for k in ticks]
    n = len(ys)
    my = sum(ys) / n
    mr = sum(rs) / n
    slope = sum((y - my) * (r - mr) for y, r in zip(ys, rs)) / sum((y - my) ** 2 for y in ys)
    inter = mr - slope * my
    # 圆点：2.5~6pt 的填充圆
    dots = [((it['rect'].x0 + it['rect'].x1) / 2, (it['rect'].y0 + it['rect'].y1) / 2)
            for it in p.get_drawings()
            if 2.5 < it['rect'].width < 6 and 2.5 < it['rect'].height < 6 and it.get('fill')]
    cols = {'2026': (110, 195), '2027': (200, 260), '2028': (285, 330),
            '2029': (360, 400), 'longer': (440, 480)}
    out = {}
    for name, (a, b) in cols.items():
        vals = sorted(round((inter + slope * y) * 8) / 8 for x, y in dots if a <= x <= b)
        cnt = {}
        for v in vals:
            cnt['%.3f' % v] = cnt.get('%.3f' % v, 0) + 1
        med = vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
        out[name] = {'counts': cnt, 'n': len(vals), 'median': round(med, 3)}
    return out


def main(argv):
    check = '--check' in argv
    d, url = latest_sep()
    import tempfile
    tmp = os.path.join(tempfile.mkdtemp(), 'sep.pdf')
    open(tmp, 'wb').write(get(url))
    dots = extract(tmp)
    print('SEP %s-%s-%s' % (d[:4], d[4:6], d[6:]))
    for k in YEARS:
        print('  %-7s n=%2d 中位 %.3f  %s' % (k, dots[k]['n'], dots[k]['median'],
                                             dots[k]['counts']))
    if check:
        return 0
    payload = {'release': '%s-%s-%s' % (d[:4], d[4:6], d[6:]), 'source': url, 'dots': dots}
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print('已写', OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
