#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""页面一致性检查（自查工具）：页面上的数字/文案必须能对上 config 和重新计算的结果。

用法：
  python3 liqcheck.py           检查刚生成的 liq-history.html（有网络时连 config/series 一起查）
  python3 liqcheck.py --render  先重画页面再检查（离线用缓存）

退出码：0=全部通过；1=有 FAIL。
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import liqmon                      # noqa: E402

HERE = liqmon.DATA
PAGE = os.path.join(HERE, 'liq-history.html')

# 曾经出现过、但已经过时/错误的句子，页面上绝不能再有
STALE_PHRASES = [
    '还没有黄金/比特币的价格确认',      # 局限 3 的旧标题（已改为"证不了因果"）
    '本页目前只监控流动性条件，不监控资产价格',
    'RMP 购买短期国债（真放水）',        # 定性错误，已改"名义储备管理，实质扩表"
    '海耶斯绿灯',                        # 红灯叫绿灯，自相矛盾
    '**',                               # markdown 泄漏
    'None 亿', 'None 万亿', 'None bp',   # 未格式化的 None
    '%s',                               # 未填充的占位符
    '34.010 亿×10',                     # 单位写错的老句子
]

REQUIRED = [
    '美元流动性监控', '结论', 'SRF 近', 'SOFR − IORB', '准备金',
    '数据源健康', '已知局限', '方法与出处', '黄仁勋福音', '背离', '看规则回测', '缩写小抄',
    '0 token', '回测', 'FOMC',
    # 2026-12 新增块
    '点阵图与新闻面', '海耶斯窗口', '海耶斯入场条件清单', 'RMP 直观测', '方程式新闻',
]


def text_of(path):
    import html as H
    h = open(path, encoding='utf-8').read()
    h = re.sub(r'<script.*?</script>|<style.*?</style>', '', h, flags=re.S)
    h = re.sub(r'<[^>]+>', ' ', h)
    return H.unescape(re.sub(r'\s+', ' ', h))


def main(argv):
    fails = []
    render = '--render' in argv

    if render or not os.path.exists(PAGE):
        series = liqmon.load_json(liqmon.SERIES, liqmon.empty_series())
        state = liqmon.load_json(liqmon.STATE, {})
        result = liqmon.evaluate(series, liqmon.DEFAULTS)
        from liqpage import render as render_page
        liqmon.write_text_atomic(PAGE, render_page(series, state, liqmon.DEFAULTS, result))
        print('[render] 已重画页面')

    if not os.path.exists(PAGE):
        print('FAIL 页面不存在：%s' % PAGE)
        return 1

    t = text_of(PAGE)
    cfg = liqmon.load_config()
    series = liqmon.load_json(liqmon.SERIES, liqmon.empty_series())
    state = liqmon.load_json(liqmon.STATE, {})
    result = liqmon.evaluate(series, cfg)
    m = result['metrics']

    def check(name, cond, note=''):
        print(('PASS' if cond else 'FAIL') + ' ' + name + ('  ' + note if note and not cond else ''))
        if not cond:
            fails.append(name)

    # 1) 过时句子
    for ph in STALE_PHRASES:
        check('无过时句子：' + ph[:20], ph not in t)

    # 2) 必备章节
    for kw in REQUIRED:
        check('必备：' + kw, kw in t)

    # 3) 页面数字 = 重算结果（与页面同一套格式化函数）
    def yi(v):
        return '%.0f 亿' % (v / 1e8) if v is not None else None

    def wan(v):
        return '%.2f 万亿' % (v / 1e12) if v is not None else None

    def bp(v):
        return ('%+.1f' % v) if v is not None else None

    pairs = []
    if m.get('srf_max') is not None:
        pairs.append(('SRF 峰值', yi(m['srf_max'])))
    if m.get('spread_bp') is not None:
        pairs.append(('利差', bp(m['spread_bp']) + ' bp'))
    if m.get('bills_wow') is not None:
        pairs.append(('短债周增', ('%+.0f 亿' % (m['bills_wow'] / 1e8))))
    if m.get('reserves') is not None:
        pairs.append(('准备金', wan(m['reserves'])))
    if m.get('ndx_px') is not None:
        pairs.append(('纳指点位', '%.0f' % m['ndx_px']))
    for name, val in pairs:
        check('数字可追溯：%s=%s' % (name, val), val in t)

    # 4) 阈值必须等于 config（页面是 cfg 生成的，这里反向校验）
    check('阈值一致：SRF', yi(cfg['srf_stress_abs']) in t)
    check('阈值一致：短债', yi(cfg['bills_purchase_wow']) in t)
    check('阈值一致：准备金', wan(cfg['reserves_low']) in t)
    check('阈值一致：RRP', yi(cfg['rrp_low']) in t)
    check('阈值一致：利差', '%.0fbp' % cfg['spread_stress_bp'] in t)
    check('阈值一致：背离', '+%.0f%%' % cfg['diverge_gold_pct'] in t)

    # 4.5) 回测页：存在、有过结论段、不能超过 45 天没更新
    # 序列里不能有「未来日期」（FRED 某些日频序列会给占位行）
    try:
        import datetime as _dt
        se = liqmon.load_json(os.path.join(HERE, 'liq-series.json'), {}) or {}
        today_et = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=5)).date().isoformat()
        fut = [d for d in (se.get('daily') or {}) if d > today_et]
        check('序列无未来日期', not fut, '、'.join(sorted(fut)[:3]))
    except Exception:
        pass

    # 文本自身的顺序/重复：出处二要在出处三之前；近期日程只出现一次
    try:
        import html as _h
        raw = open(PAGE, encoding='utf-8').read()
        txt = _h.unescape(re.sub(r'<[^>]+>', ' ', raw))
        check('出处顺序（二在 三之前）', txt.find('出处二') < txt.find('出处三'))
        check('近期日程不重复', txt.count('近期日程') == 1)
        check('结论标题只出现一次', raw.count('<div class="tag">结论</div>') == 1)
        # 图表悬停提示：数量够、内容干净、点阵单位正确（曾出现 412.500%）
        tips = re.findall(r'data-tip="([^"]*)"', raw)
        check('图表悬停提示存在', len(tips) >= 300, '%d 个' % len(tips))
        check('提示内容干净', not any(('None' in t or 'nan' in t or '%s' in t) for t in tips))
        check('点阵提示单位正确', not any('412.' in t for t in tips))
        check('提示脚本已注入', "closest('[data-tip]')" in raw)
        # 规则 ID 必须全部汉化（曾出现 LEAD_CONFIRM 直接上屏）
        # 只检查「最近触发记录」那一段（科普里引用规则英文名是有意的）
        seg = txt[txt.find('最近触发记录'):txt.find('七、')]
        leaked = [rid for rid in ('LEAD_CONFIRM', 'RMP_OPS', 'RMP_RESTART', 'EQ_BLOOD',
                                  'DIVERGENCE', 'STRESS_PERSIST', 'BUFFER_THIN') if rid in seg]
        check('触发记录已汉化', not leaked, '、'.join(leaked))
        # 分析链与清单口径一致：清单说恢复买债 ✓，正文就不能再说 ✗
        if ('恢复买债（RMP）' in txt and '官方公告' in txt):
            check('救市条件口径一致', '恢复买债 ✗' not in txt)
    except OSError:
        pass

    # 页面比 state/series 旧 = 拿旧页对新数据，容易误判
    try:
        st = os.path.join(HERE, 'liq-state.json')
        se = os.path.join(HERE, 'liq-series.json')
        if os.path.exists(PAGE) and os.path.exists(st):
            if os.path.getmtime(PAGE) < max(os.path.getmtime(st), os.path.getmtime(se)):
                print('WARN 页面比 state/series 旧，检查前建议先 --render')
    except OSError:
        pass
    bt = os.path.join(HERE, 'liq-backtest.html')
    if not os.path.exists(bt):
        print('WARN 回测页暂缺（首次/新环境正常，回测任务会生成）')
    if os.path.exists(bt):
        btxt = text_of(bt)
        check('回测页有结论段', '结论（先说答案' in btxt)
        age_days = (time.time() - os.path.getmtime(bt)) / 86400
        check('回测页未过期(<45天)', age_days < 45, '%.0f 天前' % age_days)

    # 5) 状态灯文案
    light = result['light']
    light_txt = {'green': '无压力', 'yellow': '挤压/逼宫中 · 等联储转向',
                 'red': 'RMP 计划已公布', 'grey': '数据不足'}.get(light, '')
    if light_txt:
        check('状态灯文案：' + light_txt, light_txt in t)

    # 5b) 红灯说明必须与真实触发来源一致（曾出现「+53 亿已达触发线 150 亿」这种自相矛盾）
    try:
        m = result.get('metrics') or {}
        bw = m.get('bills_wow')
        thr = liqmon.DEFAULTS['bills_purchase_wow']
        if bw is not None and bw < thr:
            check('未过线时不得声称过线', '已达触发线' not in t)
        per = m.get('rmp_period') or {}
        if result.get('light') == 'red' and per.get('rmp'):
            check('红灯文案含官方公告', '公告重启 RMP' in t)
    except Exception:
        pass

    # 5c) 周度表不应把一周拆成两行（相邻 ≤3 天各有一行 = 没合并）
    try:
        import datetime as _dt2
        wd = sorted(set(re.findall(r'(20\d\d-\d\d-\d\d)</td>', t)))
        split = []
        for a, b in zip(wd, wd[1:]):
            gap = (_dt2.date.fromisoformat(b) - _dt2.date.fromisoformat(a)).days
            if 0 < gap <= 3:
                split.append('%s/%s' % (a, b))
        check('周度表已合并同周行', not split, '、'.join(split[:2]))
    except Exception:
        pass

    # 6) 规则文案与页面对应
    for r in result['rules']:
        frag = r['text'][:18]
        check('规则上屏：' + frag, frag in t)

    print('\nFAIL %d 项' % len(fails))
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
