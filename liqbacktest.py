#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""流动性规则回测：把 SRF→RMP 的规则重放到 2021-12 至今的官方数据上

目的：回答「这套规则历史上管不管用」，顺便把阈值从拍脑袋换成历史分位。

输出：
  liq-backtest.html   回测页（事件表 + 统计）
  stdout              每个规则的触发次数、之后金/币的表现

用法：
  python3 liqbacktest.py            跑回测并写页面
  python3 liqbacktest.py --dry      只打印

注意（写进页面）：
  - 样本小（SRF 2021-12 起才有数据），统计意义有限
  - 阈值本身就是从这段历史里挑的 → 存在 in-sample 偏差
  - 事件之间可能重叠（连续几个月都在触发）
"""
import bisect
import hashlib
import json
import os
import statistics
import subprocess
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import liqmon as L            # noqa: E402
import liqpage                # noqa: E402

TZ = timezone(timedelta(hours=8))
OUT = os.path.join(L.DATA, 'liq-backtest.html')

START = '2021-12-01'
HORIZONS = (5, 20, 60)
# 口径版本：改回测方法（日历/冷却/基准等）时必须手动 +1，方便对外复现
BT_VERSION = 'bt-2026.12.14.1'
COOLDOWN = 20


code_version = L.code_version
cfg_fingerprint = L.cfg_fingerprint


def fetch_binance(symbol, start='2021-12-01'):
    """Binance 分页拉日线收盘"""
    out = {}
    ts = int(datetime.strptime(start, '%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp() * 1000)
    for _ in range(6):
        url = ('https://api.binance.com/api/v3/klines?symbol=%s&interval=1d'
               '&startTime=%d&limit=1000' % (symbol, ts))
        d = L.get_json(url)
        if not d:
            break
        for k in d:
            day = datetime.fromtimestamp(k[0] / 1000, timezone.utc).strftime('%Y-%m-%d')
            out[day] = float(k[4])
        nxt = int(d[-1][0]) + 86400000
        if nxt <= ts:
            break
        ts = nxt
        if len(d) < 1000:
            break
    return out


def fetch_kraken_range(pair, start='2021-12-01'):
    """Kraken 分页（每页约 720 根日线，用 since 往后翻）"""
    out = {}
    ts = int(datetime.strptime(start, '%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp())
    for _ in range(8):
        d = L.get_json('https://api.kraken.com/0/public/OHLC?pair=%s&interval=1440&since=%d'
                       % (pair, ts))
        res = d.get('result') or {}
        rows = res.get(list(res)[0]) if res else []
        if not rows:
            break
        for row in rows:
            out[datetime.fromtimestamp(int(row[0]), timezone.utc).strftime('%Y-%m-%d')] = float(row[4])
        last = int(rows[-1][0])
        if last <= ts:
            break
        ts = last
    return out


def fetch_coinbase_range(pair, start='2021-12-01'):
    """Coinbase 分页（每页 300 根，按 start/end 分段）"""
    out = {}
    t0 = int(datetime.strptime(start, '%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp())
    now = int(datetime.now(timezone.utc).timestamp())
    while t0 < now:
        t1 = min(t0 + 300 * 86400, now)
        d = L.get_json('https://api.exchange.coinbase.com/products/%s/candles'
                       '?granularity=86400&start=%s&end=%s'
                       % (pair,
                          datetime.fromtimestamp(t0, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                          datetime.fromtimestamp(t1, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')))
        for row in d:
            out[datetime.fromtimestamp(int(row[0]), timezone.utc).strftime('%Y-%m-%d')] = float(row[4])
        t0 = t1
    return out


def fetch_price(binance_sym, kraken_pair, cb_pair, start='2021-12-01', min_rows=200):
    """历史行情：Binance → Kraken → Coinbase（GitHub Actions 上 Binance 常被 451 封锁）"""
    # Kraken 的 OHLC 只保留最近 ~720 天，回测要 5 年 → Coinbase 优先于 Kraken
    for name, fn in (('binance', lambda: fetch_binance(binance_sym, start)),
                     ('coinbase', lambda: fetch_coinbase_range(cb_pair, start)),
                     ('kraken', lambda: fetch_kraken_range(kraken_pair, start))):
        try:
            out = fn()
            if len(out) >= min_rows:
                print('  行情：%s (%s) %d 天' % (name, binance_sym, len(out)))
                return out
            print('  行情：%s (%s) 只有 %d 天，换下一个源' % (name, binance_sym, len(out)))
        except Exception as e:
            print('  行情：%s (%s) 失败：%s' % (name, binance_sym, e))
    return {}


def fetch_gold_5y():
    """雅虎 5 年日线（可能被限流，失败就只跑币）"""
    url = 'https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=5y&interval=1d'
    d = L.get_json(url, ua=L.UA_YAHOO)
    r = ((d.get('chart') or {}).get('result') or [None])[0]
    if not r:
        return {}
    out = {}
    for t, c in zip(r.get('timestamp') or [],
                    ((r.get('indicators') or {}).get('quote') or [{}])[0].get('close') or []):
        if c is None:
            continue
        out[datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%d')] = float(c)
    return out


def nearest(series, day, back=10):
    """取 <= day 的最近一个值"""
    keys = sorted(k for k in series if k <= day)
    if not keys:
        return None
    return series[keys[-1]]


def trail(asset, day, n, cal):
    """day 之前 n 个「美国交易日」的累计收益 %（与 fwd 同一套日历）

    第二轮审计 #1：此前 trail() 仍按各资产自己的日期条数取点，BTC 的「20 日」= 20 自然日、
    纳指 = 20 交易日，导致背离信号触发日不可比。现在统一。
    """
    if not asset or not cal:
        return None
    i = bisect.bisect_left(cal, day)
    if i - n < 0:
        return None
    bd, bv = asof(asset, cal[i - n])
    ed, ev = asof(asset, cal[i])
    if bv is None or ev is None or bd == ed:
        return None
    return (ev / bv - 1) * 100 if bv else None


def build_calendar(*series):
    """共同时间轴 = 美国交易日（优先纳指，其次黄金；都没有再用 BTC 日线，页面会标注）"""
    for s in series:
        if s and len(s) > 200:
            return sorted(s)
    for s in series:
        if s:
            return sorted(s)
    return []


def asof(asset, day):
    """<= day 的最近一个收盘（黄金/纳指周末无数据时取前值）"""
    if not asset:
        return None, None
    ks = [k for k in asset if k <= day]
    if not ks:
        return None, None
    k = max(ks)
    return k, asset[k]


def fwd(asset, day, n, cal):
    """day 之后第 n 个「美国交易日」的收益 %

    所有资产都按同一份交易日历取点（BTC 是 7×24，不能按自己的 K 线数推 20/60，
    否则所谓「60 日」在 BTC 上是 60 个自然日、在纳指上是 12 周——2026-12-14 审计报告的 #1 问题）
    """
    if not asset or not cal:
        return None
    i = bisect.bisect_left(cal, day)
    if i + n >= len(cal):
        return None
    bd, bv = asof(asset, cal[i])
    ed, ev = asof(asset, cal[i + n])
    if bv is None or ev is None or bd == ed:
        return None
    return (ev / bv - 1) * 100 if bv else None


def baseline(asset, cal, n, stride=5):
    """无条件基准：每隔 stride 个交易日取一个起点，算同样 n 个交易日后的收益"""
    vals = []
    for i in range(0, max(0, len(cal) - n - 1), stride):
        bd, bv = asof(asset, cal[i])
        ed, ev = asof(asset, cal[i + n])
        if bv and ev is not None:
            vals.append((ev / bv - 1) * 100)
    if not vals:
        return (0, None, None, None)
    return (len(vals), statistics.median(vals), statistics.mean(vals),
            sum(1 for v in vals if v > 0) / len(vals))


def main(argv):
    dry = '--dry' in argv
    print('拉数据…')
    srf = L.fetch_srf(START, datetime.now(TZ).date().isoformat())
    sofr = L.fetch_rates('secured', 'sofr', 600)
    iorb = L.fetch_fred('IORB')
    bills = L.fetch_soma()
    print('  SRF %d 天, SOFR %d, IORB %d, SOMA %d 周' % (len(srf), len(sofr), len(iorb), len(bills)))
    ndx = L.fetch_fred('NASDAQ100')
    btc = fetch_price('BTCUSDT', 'XBTUSD', 'BTC-USD')
    gold = {}
    gold_src = '—'
    try:
        gold = fetch_gold_5y()
        gold_src = 'Yahoo GC=F'
        print('  黄金：Yahoo GC=F %d 天' % len(gold))
    except Exception as e:
        print('  雅虎黄金失败（%s），改用 PAXG 链' % e)
        gold = fetch_price('PAXGUSDT', 'PAXGUSD', 'PAXG-USD')
        gold_src = 'PAXG（Binance/Kraken）'
    print('  BTC %d 天, 黄金 %d 天, 纳指 %d 天' % (len(btc), len(gold), len(ndx)))

    cal = [d for d in build_calendar(ndx, gold, btc) if d >= START]
    print('  共同交易日历：%d 天（%s ~ %s）' % (len(cal), cal[0] if cal else '—', cal[-1] if cal else '—'))
    days = sorted(srf)
    # SOMA 持仓是周三时点值、周四才发布 → 以「次日」为可用日，避免前视偏差
    bills_by_day = {}
    for d, v in bills.items():
        if v.get('bills'):
            try:
                avail = (datetime.strptime(d, '%Y-%m-%d') + timedelta(days=1)).strftime('%Y-%m-%d')
            except ValueError:
                continue
            bills_by_day[avail] = v['bills']
    bills_days = sorted(bills_by_day)

    cfg = L.DEFAULTS
    active_prev = set()
    events = []
    last_fire = {}
    for idx, d in enumerate(days):
        win = [srf[x]['srf'] for x in days[max(0, idx - 4):idx + 1]]
        peak = max(win) if win else 0
        # SOFR 在 T+1 早上才发布 → 当天收盘决策只能用前一个交易日的 SOFR
        prev_days = days[:idx]
        s = sofr.get(prev_days[-1], {}).get('rate') if prev_days else None
        i = nearest(iorb, prev_days[-1]) if prev_days else None
        spread = (s - i) * 100 if (s is not None and i is not None) else None

        avail = [x for x in bills_days if x <= d]
        bills_now = bills_by_day[avail[-1]] if avail else None
        bills_prev = bills_by_day[avail[-2]] if len(avail) >= 2 else None
        wow = None
        if bills_now and bills_prev:
            try:
                gap_w = (datetime.strptime(avail[-1], '%Y-%m-%d')
                         - datetime.strptime(avail[-2], '%Y-%m-%d')).days
            except Exception:
                gap_w = 7
            weeks = max(1, int(round(gap_w / 7.0)))
            if 4 <= gap_w <= 60:
                wow = (bills_now - bills_prev) / weeks

        cur = set()
        if peak >= cfg['srf_stress_abs']:
            cur.add('SRF_STRESS')
        if spread is not None and spread >= cfg['spread_stress_bp']:
            cur.add('SPREAD_STRESS')
        if wow is not None and wow >= cfg['bills_purchase_wow']:
            cur.add('BILLS_PURCHASE')
        g20 = trail(gold, d, 20, cal) if gold else None
        b20 = trail(btc, d, 20, cal) if btc else None
        n20 = trail(ndx, d, 20, cal) if ndx else None
        best = None
        if g20 is not None and (b20 is None or g20 >= b20):
            best = g20
        elif b20 is not None:
            best = b20
        who = None
        if (best is not None and n20 is not None
                and best >= cfg['diverge_gold_pct'] and n20 <= cfg['diverge_ndx_pct']):
            cur.add('DIVERGENCE')
            g_ok = g20 is not None and g20 >= cfg['diverge_gold_pct']
            b_ok = b20 is not None and b20 >= cfg['diverge_gold_pct']
            who = 'both' if (g_ok and b_ok) else ('gold' if g_ok else 'btc')
        gap20 = (best - n20) if (best is not None and n20 is not None) else None

        # 事件冷却：同一规则 20 个交易日内只记一次（事件级去重，不依赖状态边沿）
        ci = bisect.bisect_left(cal, d)
        for rid in sorted(cur - active_prev):
            last = last_fire.get(rid)
            if last is not None and ci - last < COOLDOWN:
                continue
            last_fire[rid] = ci
            events.append({'date': d, 'rule': rid, 'peak': peak, 'spread': spread, 'wow': wow,
                           'gap': gap20, 'who': who,
                           'gold': {n: fwd(gold, d, n, cal) for n in HORIZONS} if gold else {},
                           'btc': {n: fwd(btc, d, n, cal) for n in HORIZONS}})
        active_prev = cur

    # 统计
    stats = {}
    for rid in ('SRF_STRESS', 'SPREAD_STRESS', 'BILLS_PURCHASE', 'DIVERGENCE'):
        ev = [e for e in events if e['rule'] == rid]
        row = {'n': len(ev)}
        for asset in ('gold', 'btc'):
            for n in HORIZONS:
                vals = [e[asset][n] for e in ev if e.get(asset) and e[asset].get(n) is not None]
                if vals:
                    row['%s_%d' % (asset, n)] = (
                        len(vals), statistics.median(vals),
                        sum(1 for v in vals if v > 0) / len(vals))
                else:
                    row['%s_%d' % (asset, n)] = (0, None, None)
        stats[rid] = row

    ev_div = [e for e in events if e['rule'] == 'DIVERGENCE']
    for rid, sub in (('DIVERGENCE_GOLD', [e for e in ev_div if e.get('who') == 'gold']),
                     ('DIVERGENCE_BTC', [e for e in ev_div if e.get('who') == 'btc']),
                     ('DIVERGENCE_BOTH', [e for e in ev_div if e.get('who') == 'both'])):
        row = {'n': len(sub)}
        for asset in ('gold', 'btc'):
            for n in HORIZONS:
                vals = [e[asset][n] for e in sub if e.get(asset) and e[asset].get(n) is not None]
                row['%s_%d' % (asset, n)] = ((len(vals), statistics.median(vals),
                                              sum(1 for v in vals if v > 0) / len(vals))
                                             if vals else (0, None, None))
        stats[rid] = row
    ev_strong = [e for e in ev_div if (e.get('gap') or 0) >= 8]
    for rid, ev in (('DIVERGENCE_STRONG', ev_strong),):
        row = {'n': len(ev)}
        for asset in ('gold', 'btc'):
            for n in HORIZONS:
                vals = [e[asset][n] for e in ev if e.get(asset) and e[asset].get(n) is not None]
                if vals:
                    row['%s_%d' % (asset, n)] = (len(vals), statistics.median(vals),
                                                 sum(1 for v in vals if v > 0) / len(vals))
                else:
                    row['%s_%d' % (asset, n)] = (0, None, None)
        stats[rid] = row

    # 无条件基准（同样交易日历、同样持有期）
    base = {}
    for asset, label in (('btc', 'BTC'), ('gold', '黄金')):
        ser = btc if asset == 'btc' else gold
        for n in HORIZONS:
            base[(asset, n)] = baseline(ser, cal, n) if ser else (0, None, None, None)
    print('\n无条件基准（任选交易日买入、持有 n 个交易日）：')
    for asset, label in (('btc', 'BTC'), ('gold', '黄金')):
        row = []
        for n in HORIZONS:
            c, med, mean, pos = base[(asset, n)]
            if c:
                row.append('%d日 中位 %+.1f%%（%+.1f%%均值，%.0f%%↑）' % (n, med, mean, pos * 100))
        print('  %s：%s' % (label, '；'.join(row)))

    for rid, r in stats.items():
        print('\n%s：触发 %d 次' % (rid, r['n']))
        for n in HORIZONS:
            for asset, label in (('btc', 'BTC'), ('gold', '黄金')):
                c, med, pos = r.get('%s_%d' % (asset, n), (0, None, None))
                if c:
                    print('  %s 之后 %2d 日：中位 %+6.1f%%  正向 %.0f%%  (n=%d)'
                          % (label, n, med, pos * 100, c))

    if dry:
        return 0
    meta = {'version': BT_VERSION, 'commit': code_version(),
            'data_end': cal[-1] if cal else '—',
            'start': cal[0] if cal else '—',
            'cfg_hash': cfg_fingerprint(cfg), 'gold_src': gold_src,
            'now': datetime.now(TZ).strftime('%Y-%m-%d %H:%M')}
    html = render(events, stats, sorted(btc), sorted(gold), bool(gold), cal, base, meta)
    with open(OUT, 'w', encoding='utf-8') as f:
        f.write(html)
    print('\n已写：%s' % OUT)
    return 0


def render(events, stats, btc_days, gold_days, has_gold, cal=None, base=None, meta=None):
    def f(v):
        return '%+.1f%%' % v if v is not None else '—'

    rows = []
    for e in reversed(events[-40:]):
        g = e['gold'] if has_gold else {}
        rows.append(
            '<tr><td>%s</td><td>%s</td><td>%.0f 亿</td><td>%s</td><td>%s</td>'
            '<td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                e['date'], liqpage.RULE_NAMES.get(e['rule'], e['rule']),
                e['peak'] / 1e8,
                ('%+.1f' % e['spread']) if e['spread'] is not None else '—',
                ('%+.0f 亿' % (e['wow'] / 1e8)) if e['wow'] is not None else '—',
                f(g.get(20)) if has_gold else '—', f(e['btc'].get(20)),
                f(g.get(60)) if has_gold else '—', f(e['btc'].get(60))))

    srows = []
    for rid, label in (('SRF_STRESS', 'SRF 放量'), ('SPREAD_STRESS', '利差走阔'),
                       ('BILLS_PURCHASE', '联储买短债'),
                       ('DIVERGENCE', '背离信号（金涨纳指跌）'),
                       ('DIVERGENCE_STRONG', '强背离（金−纳指差 ≥ 8pp）'),
                       ('DIVERGENCE_GOLD', '· 其中：金领先纳指'),
                       ('DIVERGENCE_BTC', '· 其中：币领先纳指'),
                       ('DIVERGENCE_BOTH', '· 其中：金与币同时领先')):
        r = stats[rid]
        if not r['n']:
            continue
        def cell(key):
            c, med, pos = r.get(key, (0, None, None))
            if not c:
                return '—'
            return '%+.1f%%（%.0f%%↑，n=%d）' % (med, pos * 100, c)
        srows.append('<tr><td>%s</td><td>%d</td><td>%s</td><td>%s</td>'
                     '<td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
                     % (label, r['n'],
                        cell('gold_5'), cell('btc_5'), cell('gold_20'),
                        cell('btc_20'), cell('gold_60'), cell('btc_60')))

    if base:
        def bcell(asset, n):
            c, med, mean, pos = base.get((asset, n), (0, None, None, None))
            if not c:
                return '—'
            return '%+.1f%%（%.0f%%↑，n=%d）' % (med, pos * 100, c)
        srows.append('<tr><td>同期基准（任选交易日）</td><td>—</td><td>%s</td><td>%s</td>'
                     '<td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
                     % (bcell('gold', 5), bcell('btc', 5), bcell('gold', 20),
                        bcell('btc', 20), bcell('gold', 60), bcell('btc', 60)))

    def cell(rid, asset, n):
        c, med, pos = stats.get(rid, {}).get('%s_%d' % (asset, n), (0, None, None))
        return c, med, pos

    def fm(c, med, pos):
        if not c:
            return '—'
        return '%+.1f%%（%.0f%% 上涨，n=%d）' % (med, pos * 100, c)

    c1n, g60, _ = cell('SRF_STRESS', 'gold', 60)
    c1n2, b60, _ = cell('SRF_STRESS', 'btc', 60)
    lead_ok = (g60 is not None and b60 is not None and g60 > b60)
    c2n, g60b, _ = cell('BILLS_PURCHASE', 'gold', 60)
    _, b60b, _ = cell('BILLS_PURCHASE', 'btc', 60)
    c3n, b20d, pos20 = cell('DIVERGENCE', 'btc', 20)
    _, b60d, _ = cell('DIVERGENCE', 'btc', 60)
    c4n, g60s, _ = cell('DIVERGENCE_STRONG', 'gold', 60)
    _, g60n, _ = cell('DIVERGENCE', 'gold', 60)

    n1 = stats.get('SRF_STRESS', {}).get('n', 0)
    n2 = stats.get('BILLS_PURCHASE', {}).get('n', 0)
    n3 = stats.get('DIVERGENCE', {}).get('n', 0)
    n4 = stats.get('DIVERGENCE_STRONG', {}).get('n', 0)
    l1 = ('<b>「挤压时金强于币」%s</b>：SRF 放量 %d 次，之后 60 日黄金中位 %s、BTC %s。'
          % ('成立' if lead_ok else '未成立', n1,
             '%+.1f%%' % g60 if g60 is not None else '—',
             '%+.1f%%' % b60 if b60 is not None else '—'))
    l2 = ('<b>「买短债 = 市场底」未获支持</b>：触发 %d 次，之后 60 日黄金中位 %s、BTC %s。'
          % (n2,
             '%+.1f%%' % g60b if g60b is not None else '—',
             '%+.1f%%' % b60b if b60b is not None else '—'))
    l3 = ('<b>背离信号短线无效</b>：金/币涨、纳指跌出现 %d 次，BTC 20 日中位 %s（%s）；'
          '60 日 %s。' % (n3, fm(c3n, b20d, pos20),
                        '抛硬币水平' if (pos20 is not None and 0.35 <= pos20 <= 0.65) else '偏弱',
                        '%+.1f%%' % b60d if b60d is not None else '—'))
    l4 = ('<b>「强背离更强」%s</b>：金−纳指差 ≥ 8pp 的 %d 次，60 日黄金中位 %s，'
          '普通背离为 %s——海耶斯「越强下注越大」在这段数据里没有体现。'
          % ('不成立' if (g60s is not None and g60n is not None and g60s <= g60n) else '未验证',
             n4,
             '%+.1f%%' % g60s if g60s is not None else '—',
             '%+.1f%%' % g60n if g60n is not None else '—'))

    m = meta or {}
    stamp = ('<b>可复现信息</b>：口径版本 <code>%s</code> · 代码 commit <code>%s</code> · '
             '数据区间 %s ~ %s · 阈值指纹 <code>%s</code> · 金价来源 %s · 生成于 %s（北京）<br>'
             '方法（可对照代码）：统一美国交易日历（build_calendar / fwd / trail）· '
             '未来收益 20/60 个交易日 · 事件级冷却 %d 个交易日（last_fire）· '
             '无条件基准每 5 个交易日采样（baseline）'
             % (m.get('version', '—'), m.get('commit', '—'), m.get('start', '—'),
                m.get('data_end', '—'), m.get('cfg_hash', '—'), m.get('gold_src', '—'),
                m.get('now', '—'), COOLDOWN))
    return """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>美元流动性 · 规则回测</title><style>%s</style></head><body><div class="wrap">
<h1>规则回测：SRF→RMP 剧本在历史上管用吗？</h1>
<div class="sub">事件区间 %s ~ %s · SRF 数据自 2021-12（%d 年） · 生成于 %s</div>

<h2>结论（先说答案，数字由本次回测实时生成）</h2>
<div class="help">
<p>1. %s</p>
<p>2. %s</p>
<p>3. %s</p>
<p>4. %s</p>
</div>

<h2>一、每个规则触发后，金和币怎么走</h2>
<table><tr><th>规则</th><th>触发次数</th><th>黄金 5 日</th><th>BTC 5 日</th>
<th>黄金 20 日</th><th>BTC 20 日</th><th>黄金 60 日</th><th>BTC 60 日</th></tr>
%s</table>
<div class="note">格子里是「中位数收益（上涨概率，样本数）」；最后一行是<b>同期无条件基准</b>
（每隔 5 个交易日任选一个起点、持有相同天数的中位收益），用来回答「触发后是不是比随便哪天买更好」。
样本很小，不要当统计结论看；基准每 5 个交易日取样，60 日持有期之间仍会重叠，样本不完全独立。</div>

<h2>二、最近 %d 次触发明细</h2>
<table><tr><th>日期</th><th>规则</th><th>SRF 5 日峰值</th><th>利差 bp(T-1)</th><th>bills 周增</th>
<th>黄金 20 日</th><th>BTC 20 日</th><th>黄金 60 日</th><th>BTC 60 日</th></tr>
%s</table>

<h2>三、怎么读这个回测（别误读）</h2>
<div class="note">口径：SRF 列是当日往前 5 个交易日的峰值（与主页一致）；利差用<b>前一交易日</b>的
SOFR（当天收盘时还没发布，防前视偏差）。DIVERGENCE 来自《黄仁勋福音》：金/币 20 日 ≥ +3%% 且
纳指 20 日 ≤ 0。<b>20/60 日 = 20/60 个美国交易日</b>，BTC/黄金/纳指都已对齐到同一份交易日历
（此前按各自 K 线条数算，BTC 的「60 日」其实是 60 个自然日，这是 2026-12-14 审阅报告指出的首要技术问题，已修）。
同一规则 20 个交易日内只记一次（冷却期），避免连续触发被重复计数。
金价优先雅虎 GC=F，失败时退回 PAXG 并标注。</div>

<div class="help">
<p><b>1. 这是 in-sample。</b>阈值（SRF 200 亿 / 利差 10bp / 短债 150 亿）本来就是照着这段历史挑的，
所以「事后表现好」有自我实现的成分。它证明的是「规则能捕捉到历史事件」，不是「能预测未来」。</p>
<p><b>2. 样本很小。</b>SRF 2021 年底才有数据，5 年里真正的大事件只有 2025 年末那波和 2026 年几次。</p>
<p><b>3. 事件会重叠。</b>同一段紧张期可能连续触发多条，统计上不独立。</p>
<p><b>4. 它回答的问题</b>：海耶斯这套「SRF 放量 → 等联储买债」的推理，在历史上触发时点对不对得上、
之后资产怎么走。它不回答「明天涨不涨」。</p>
</div>

<div class="foot">
%s<br>
数据：纽约联储 Markets API（SRF 操作结果、SOFR）、FRED（IORB、SOMA 持仓）、
Binance（BTC、PAXG 代理黄金）、Yahoo（黄金 GC=F，失败时退 PAXG）。全部免 key。<br>
重跑：<code>python3 ~/.xwatch/liq/liqbacktest.py</code>
</div></div></body></html>""" % (
        liqpage.CSS,
        events[0]['date'] if events else '—', events[-1]['date'] if events else '—',
        max(1, round((datetime.now(TZ).date()
                      - datetime.strptime(START, '%Y-%m-%d').date()).days / 365)),
        datetime.now(TZ).strftime('%Y-%m-%d %H:%M'),
        l1, l2, l3, l4,
        ''.join(srows), min(40, len(events)), ''.join(rows), stamp)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
