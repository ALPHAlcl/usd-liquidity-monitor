#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""美元流动性监控 v1（0 token / 纯 stdlib / keyless）

思路来源：Arthur Hayes 2026-12-02 推文
  SRF 用量飙升 → 联储被迫从「临时接盘」转向 RMP 买短债 → 准备金回流
  → 黄金先动、风险资产见底（marker of market bottom）
本脚本把这条推理拆成可观测的数据点 + 状态机，只在状态变化时通知。

数据源（2026-12-03 全部实测可用，均免 key）：
  SRF 每日操作结果   markets.newyorkfed.org/api/rp/results/search.json?operationTypes=Repo
  SOFR/EFFR/OBFR     markets.newyorkfed.org/api/rates/{secured|unsecured}/{rate}/last/{n}.json
  IORB/准备金/TGA/RRP FRED fredgraph.csv?id=<SERIES>（单序列；必须 HTTP/1.1）
  SOMA 持仓（含 bills）markets.newyorkfed.org/api/soma/summary.json（返回全历史）

文件（均在脚本同目录）：
  liq-series.json   日/周序列缓存；每次运行增量 upsert，睡眠/关机留下的洞可自愈
  liq-state.json    状态灯 + 已通知规则（防止重复通知）
  liq-config.json   阈值覆盖（可选；不存在则用 DEFAULTS）
  liq.log           人读日志
  liq-history.html  汇总页（每次运行重写）
  .liq.lock         并发锁
  .heartbeat        心跳戳（看门狗用）

用法：
  python3 liqmon.py             正常跑一轮
  python3 liqmon.py --dry       只打印，不写文件、不发通知
  python3 liqmon.py --render    不联网，用缓存重画页面
  python3 liqmon.py --backfill  强制回补 400 天 SRF 历史
环境：
  LIQ_NO_NOTIFY=1               不发通知（测试用）
"""
import fcntl
import html as H
import json
import re
import signal
import os
import subprocess
import sys
import time
import urllib.error
from email.utils import parsedate_to_datetime
import urllib.request
from datetime import datetime, timedelta, timezone

DIR = os.path.dirname(os.path.abspath(__file__))
# 数据/页面可以放别处（CI 里用 LIQ_DATA_DIR 指到 data/ 目录，代码目录保持只读）
DATA = os.environ.get('LIQ_DATA_DIR') or DIR
SERIES = os.path.join(DATA, 'liq-series.json')
STATE = os.path.join(DATA, 'liq-state.json')
CONFIG = os.path.join(DATA, 'liq-config.json')
LOG = os.path.join(DATA, 'liq.log')
PAGE = os.path.join(DATA, 'liq-history.html')
LOCK = os.path.join(DATA, '.liq.lock')
HEARTBEAT = os.path.join(DATA, '.heartbeat')

# 云端/跨平台通知（二选一，都没配就退回本机通知）：
#   LIQ_BARK_KEY      → 推送到手机 Bark App
#   LIQ_WEBHOOK_URL   → POST JSON {"title","body","url"} 到任意 webhook（Telegram 中继/Slack/自建都行）
BARK_KEY = os.environ.get('LIQ_BARK_KEY', '').strip()
WEBHOOK = os.environ.get('LIQ_WEBHOOK_URL', '').strip()
# 通知用的小工具（可选）：优先环境变量 LIQ_XNOTIFY，其次同目录上级的 xnotify/XNotify.app。
# 没有就用 macOS 系统通知（osascript）兜底。
XNOTIFY = (os.environ.get('LIQ_XNOTIFY')
           or os.path.join(os.path.dirname(DIR), 'xnotify', 'XNotify.app'))

NYFED = 'https://markets.newyorkfed.org'
FRED = 'https://fred.stlouisfed.org/graph/fredgraph.csv'
try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo('America/New_York')
except Exception:                     # 极老的 Python/pytz 缺失时退回固定 UTC-5
    ET = None


def code_version():
    """当前发布代码的 commit（优先级：环境变量 → liq-commit.txt → 往上找 .git）"""
    import subprocess
    env = os.environ.get('LIQ_COMMIT') or os.environ.get('GITHUB_SHA') or ''
    if env:
        return env[:7]
    for base in (os.path.dirname(os.path.abspath(__file__)), DATA, os.getcwd()):
        f = os.path.join(base, 'liq-commit.txt')
        if os.path.exists(f):
            try:
                v = open(f, encoding='utf-8').read().strip()
                if v:
                    return v[:7]
            except Exception:
                pass
    try:
        out = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'],
                             cwd=os.path.dirname(os.path.abspath(__file__)),
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or 'unknown'
    except Exception:
        return 'unknown'


def cfg_fingerprint(cfg):
    """参与判灯的阈值排序后 sha1 前 8 位，用于页面溯源"""
    import hashlib
    import json as _json
    keys = ('srf_stress_abs', 'spread_stress_bp', 'bills_purchase_wow',
            'srf_window', 'diverge_gold_pct', 'diverge_ndx_pct')
    payload = _json.dumps({k: cfg.get(k) for k in keys}, sort_keys=True)
    return hashlib.sha1(payload.encode()).hexdigest()[:8]


def et_today():
    """美国东部「今天」：有 zoneinfo 用 America/New_York（自动处理夏令时），否则退回 UTC-5"""
    if ET is not None:
        return datetime.now(ET).date().isoformat()
    return (datetime.now(timezone.utc) - timedelta(hours=5)).date().isoformat()


UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/143.0.0.0 Safari/537.36')
# FRED 对浏览器 UA 的 urllib 请求会挂住不返回（实测），用 curl 的 UA 立刻正常。
UA_FRED = 'curl/8.7.1'
# 雅虎对「带完整 Chrome 标识」的 UA 会 429，用这个短 UA 反而稳定（2026-12-14 实测）
UA_YAHOO = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'
# fxtwitter 对完整 Chrome UA 会 500，短 UA 稳定（2026-12-14 实测）
UA_TW = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'
TZ = timezone(timedelta(hours=8))

DEFAULTS = {
    'srf_stress_abs': 20e9,      # SRF 单日用量 ≥ 200 亿美元 = 挤压
    'srf_stress_pct': 0.90,      # 或 ≥ 近一年 90 分位（同时要 ≥ 下限）
    'srf_window': 5,             # 看最近 N 个交易日的峰值（Hayes 看的是"飙没飙"，不是"今天多少"）
    'srf_floor': 5e9,            # 分位数判定的绝对下限：低于 50 亿不报警

    'spread_stress_bp': 10.0,    # SOFR - IORB ≥ 10bp = 资金价格出问题
    'reserves_low': 3.0e12,      # 准备金 < 3 万亿 = 缓冲薄
    'rrp_low': 50e9,             # RRP < 500 亿 = 蓄水池见底
    'bills_purchase_wow': 15e9,  # SOMA bills 周增 ≥ 150 亿 = RMP 已启动
                                 # （2019 年那轮 RMP 约 600 亿/月 ≈ 150 亿/周；过去 4 年最大周增 161 亿）
    'stress_persist_days': 3,    # 连续 N 个交易日挤压 = 结构性问题
    'ndx_mar_low_override': 0.0,  # 逼宫线备用（数据里没有 2026-03 时启用；0=不启用）
    'diverge_gold_pct': 3.0,     # 背离信号：金/币 20 日 ≥ +3%
    'diverge_ndx_pct': 0.0,      # 且纳指 20 日 ≤ 0（海耶斯《黄仁勋福音》的买入信号）
    'notify': True,
}

# 海耶斯 12-02《黄仁勋福音》：12 月 FOMC（美东 12/8-9 决议，北京 12/10 凌晨 3 点）
FOMC_DATES = ['2026-12-10']

RULE_TEXT = {
    'SRF_STRESS':     'SRF 用量放大（资金面挤压）',
    'SPREAD_STRESS':  'SOFR 高于 IORB（借钱比存钱贵）',
    'BUFFER_THIN':    '准备金/RRP 缓冲已见底',
    'STRESS_PERSIST': '挤压已连续多日（临时性解释不成立）',
    'BILLS_PURCHASE': '联储在买短债（RMP 疑似启动）',
}


# ---------------------------------------------------------------- 基础工具

def _alarm(signum, frame):
    raise SystemExit('运行超时（%d 秒），本轮放弃，等下一轮' % signum)


def rotate(path, limit=2 * 1024 * 1024):
    """日志超过 2MB 就滚动一份（liq.log → liq.log.1，旧的 .1 覆盖）"""
    try:
        if os.path.exists(path) and os.path.getsize(path) > limit:
            os.replace(path, path + '.1')
    except OSError:
        pass


def log(msg):
    try:
        rotate(LOG)
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write('%s | %s\n' % (datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S'), msg))
    except Exception:
        pass


def http_get(url, timeout=30, retries=2, ua=None):
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': ua or UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:          # 网络/限流/超时统一重试
            last = e
            if i < retries:
                time.sleep(1.5 * (i + 1))
    raise last


def network_ok(timeout=10, tries=2):
    """开机/唤醒后快速判断是否联网。查两个关键源（纽约联储 + FRED），
    任一通了就认为在线——单个源慢/挂不该把整轮打成离线（14:15 那次误判：
    纽约联储响应 8.4s > 旧的 6s 超时）。"""
    urls = (
        (NYFED + '/api/rates/secured/sofr/last/1.json', UA),
        ('https://fred.stlouisfed.org/graph/fredgraph.csv?id=IORB', UA_FRED),
    )
    for _ in range(tries):
        for url, ua in urls:
            try:
                req = urllib.request.Request(url, headers={'User-Agent': ua})
                with urllib.request.urlopen(req, timeout=timeout):
                    return True
            except Exception:
                continue
        time.sleep(1.0)
    return False


def get_json(url, ua=None):
    return json.loads(http_get(url, ua=ua).decode('utf-8', 'replace'))


def parse_date(s):
    return datetime.strptime(s, '%Y-%m-%d').date()


def fmt_syi(v):
    """带符号亿；小于 1 亿保留一位小数（避免 +0 亿）"""
    if v is None:
        return '—'
    if 0 < abs(v) < 1e8:
        return '%+.1f 亿' % (v / 1e8)
    return '%+.0f 亿' % (v / 1e8)


def fmt_yi(v):
    """美元 → 亿；小于 1 亿保留一位小数（SRF 0.001B 别显示成 0 亿，会被当成没数据）"""
    if v is None:
        return '—'
    if abs(v) >= 1e8:
        return '%.0f 亿' % (v / 1e8)
    if abs(v) >= 1e6:
        return '%.0f 万' % (v / 1e4)
    return '0 亿'


def write_text_atomic(path, text):
    """先写临时文件再 rename——进程被关机/盒盖打断时不会留下半截文件。"""
    tmp = '%s.tmp.%d' % (path, os.getpid())
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def write_json_atomic(path, obj):
    write_text_atomic(path, json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True))


def load_json(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def load_config():
    cfg = dict(DEFAULTS)
    raw = load_json(CONFIG, None)
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k in DEFAULTS and isinstance(v, (int, float)) and not isinstance(v, bool):
                cfg[k] = float(v)
            elif k == 'notify' and isinstance(v, bool):
                cfg[k] = v
    return cfg


# ---------------------------------------------------------------- 数据抓取

def fetch_srf(start, end):
    """返回 {date: {srf, srf_ex_sve, ops}}；无操作的营业日不出现（视为 0）。"""
    url = ('%s/api/rp/results/search.json?startDate=%s&endDate=%s&operationTypes=Repo'
           % (NYFED, start, end))
    d = get_json(url)
    ops = (d.get('repo') or {}).get('operations') or []
    out = {}
    for o in ops:
        if o.get('operationType') != 'Repo':
            continue
        day = o.get('operationDate')
        if not day:
            continue
        amt = float(o.get('totalAmtAccepted') or 0)
        note = (o.get('note') or '').lower()
        rec = out.setdefault(day, {'srf': 0.0, 'srf_ex_sve': 0.0, 'ops': 0})
        rec['srf'] += amt
        if 'small value exercise' not in note:
            rec['srf_ex_sve'] += amt
        rec['ops'] += 1
    return out


def fetch_rates(kind, rt, n=45):
    """kind=secured|unsecured；返回 {date: {rate, p99, vol}}"""
    url = '%s/api/rates/%s/%s/last/%d.json' % (NYFED, kind, rt, n)
    d = get_json(url)
    out = {}
    for r in d.get('refRates') or []:
        out[r['effectiveDate']] = {
            'rate': float(r.get('percentRate') or 0),
            'p99': float(r.get('percentPercentile99') or 0),
            'vol': float(r.get('volumeInBillions') or 0),
        }
    return out


def fetch_fred(series_id, start=None):
    """单序列 CSV → {date: float}；FRED 偶尔返回 zip，这里只处理 CSV。
    start 给 'YYYY-MM-DD' 时用 cosd 参数只拉之后的部分（日常轮询省流量）。"""
    url = '%s?id=%s' % (FRED, series_id)
    if start:
        url += '&cosd=' + start
    raw = http_get(url, ua=UA_FRED).decode('utf-8', 'replace')
    # FRED 有些日频序列会带「未来日期」的占位行（如 IORB 给到本周晚些时候），必须丢掉：
    # 否则 series 里会多出还没发生的日期，数据日/表格都会被污染
    today_et = et_today()
    out = {}
    for line in raw.splitlines()[1:]:
        parts = line.split(',')
        if len(parts) < 2:
            continue
        d, v = parts[0].strip(), parts[1].strip()
        if not v or v == '.' or d > today_et:
            continue
        try:
            out[d] = float(v)
        except ValueError:
            continue
    if len(out) < 5:
        raise ValueError('FRED %s 返回 %d 行，疑似空响应' % (series_id, len(out)))
    return out


# ---------------------------------------------------------------- FRED 403 备胎（2026-12-21）
# 12-20 起 FRED 被 Akamai 全站 403（本机和 GitHub Actions 都一样）。下面几个走官方别的口子。

def fetch_nyfed_rrp():
    """ON RRP 余额（十亿美元，FRED RRPONTSYD 同量纲）：NY Fed Markets API"""
    d = get_json('https://markets.newyorkfed.org/api/rp/reverserepo/all/results/last/100.json')
    ops = (d.get('repo') or {}).get('operations') or []
    out = {}
    for o in ops:
        day = o.get('operationDate')
        amt = o.get('totalAmtAccepted')
        if day and amt is not None:
            out[day] = float(amt) / 1e9
    if len(out) < 30:
        raise ValueError('NY Fed RRP 只有 %d 行' % len(out))
    return out


def fetch_ndx_yahoo():
    """纳指 100：Yahoo ^NDX 日线（FRED NASDAQ100 的备胎）"""
    u = 'https://query1.finance.yahoo.com/v8/finance/chart/%5ENDX?range=2y&interval=1d'
    d = get_json(u, ua=UA_YAHOO)
    r = ((d.get('chart') or {}).get('result') or [None])[0]
    if not r:
        raise ValueError('yahoo ^NDX 无 result')
    ts = r.get('timestamp') or []
    cl = ((r.get('indicators') or {}).get('quote') or [{}])[0].get('close') or []
    out = {}
    for t, c in zip(ts, cl):
        if c is None:
            continue
        out[datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%d')] = float(c)
    if len(out) < 30:
        raise ValueError('^NDX 返回 %d 行' % len(out))
    return out


def fetch_real10_treasury():
    """10 年期 TIPS 实际利率（DFII10 的备胎）：美国财政部每日实际收益率曲线 CSV"""
    yr = datetime.now(TZ).year
    u = ('https://home.treasury.gov/resource-center/data-chart-center/interest-rates/'
         'daily-treasury-rates.csv/%d/all?type=daily_treasury_real_yield_curve'
         '&field_tdr_date_value=%d&page&_format=csv' % (yr, yr))
    raw = http_get(u, timeout=30, retries=1).decode('utf-8', 'replace')
    import csv
    import io
    out = {}
    for row in csv.DictReader(io.StringIO(raw)):
        try:
            mm, dd, yy = row['Date'].split('/')
            out['%s-%02d-%02d' % (yy, int(mm), int(dd))] = float(row['10 YR'])
        except Exception:
            continue
    if not out:
        raise ValueError('treasury real yield 解析为空')
    return out


_H41_CACHE = None


def fetch_h41_latest():
    """H.4.1 官网最新一期（FRED 403 时的备胎）：reserves / tga / walcl，单位百万美元"""
    global _H41_CACHE
    if _H41_CACHE is not None:
        return _H41_CACHE
    raw = http_get('https://www.federalreserve.gov/releases/h41/current/h41.htm',
                   timeout=30, retries=1).decode('utf-8', 'replace')
    import html as _html
    t = _html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', raw)))
    m = re.search(r'Statement of Condition of Each Federal Reserve Bank, ([A-Z][a-z]+ \d+, \d{4})', t)
    if not m:
        raise ValueError('H.4.1 找不到数据日期')
    day = datetime.strptime(m.group(1), '%B %d, %Y').strftime('%Y-%m-%d')

    def num(pat):
        mm = re.search(pat, t)
        if not mm:
            raise ValueError('H.4.1 找不到字段')
        return float(mm.group(1).replace(',', ''))

    out = {'date': day,
           'reserves': num(r'Reserve balances with Federal Reserve Banks\s+([\d,]+)'),
           'tga': num(r'Treasury, General Account\s+([\d,]+)'),
           'walcl': num(r'Total assets(?: \(0\))?\s+([\d,]+)')}
    _H41_CACHE = out
    return out


def _h41_series(key):
    h = fetch_h41_latest()
    return {h['date']: h[key]}


def fetch_soma():
    """SOMA 周度持仓全历史 → {date: {bills, notes, total}}（美元）"""
    d = get_json('%s/api/soma/summary.json' % NYFED)
    rows = ((d.get('soma') or {}).get('summary')) or []
    out = {}
    for r in rows:
        day = r.get('asOfDate')
        if not day:
            continue
        def num(k):
            try:
                return float(r.get(k) or 0)
            except (TypeError, ValueError):
                return 0.0
        out[day] = {'bills': num('bills'), 'notes': num('notesbonds'), 'total': num('total')}
    return out


GOLD_SRC = {'label': ''}


def fetch_binance(symbol, n=150):
    """Binance 日线收盘（UTC 日）。免 key。"""
    d = get_json('https://api.binance.com/api/v3/klines?symbol=%s&interval=1d&limit=%d'
                 % (symbol, n))
    out = {}
    for k in d:
        day = datetime.fromtimestamp(k[0] / 1000, timezone.utc).strftime('%Y-%m-%d')
        out[day] = float(k[4])
    return out


def parse_kraken(d):
    """Kraken OHLC → {date: close}（免 key；行格式 [time,o,h,l,c,vwap,vol,count]）"""
    res = (d.get('result') or {})
    rows = res[list(res)[0]] if res else []
    out = {}
    for row in rows:
        out[datetime.fromtimestamp(int(row[0]), timezone.utc).strftime('%Y-%m-%d')] = float(row[4])
    return out


def parse_coinbase(d):
    """Coinbase candles → {date: close}（行格式 [time,low,high,open,close,volume]）"""
    out = {}
    for row in d:
        out[datetime.fromtimestamp(int(row[0]), timezone.utc).strftime('%Y-%m-%d')] = float(row[4])
    return out


def fetch_kraken(pair):
    return parse_kraken(get_json('https://api.kraken.com/0/public/OHLC?pair=%s&interval=1440' % pair))


def fetch_coinbase(pair):
    return parse_coinbase(get_json('https://api.exchange.coinbase.com/products/%s/candles'
                                   '?granularity=86400' % pair))


def fetch_btc(n=150):
    """BTC 日线：Binance → Kraken → Coinbase 依次尝试（Binance 会被 451 地域封锁）"""
    for name, fn in (('binance', lambda: fetch_binance('BTCUSDT', n)),
                     ('kraken', lambda: fetch_kraken('XBTUSD')),
                     ('coinbase', lambda: fetch_coinbase('BTC-USD'))):
        try:
            out = fn()
            if len(out) >= 30:
                return out
        except Exception:
            continue
    raise ValueError('BTC 三个行情源全挂')


def fetch_gold_chain():
    """金价：先雅虎 GC=F，失败/空则退 PAXG 链"""
    try:
        out = fetch_gold(200)
        if len(out) >= 30:
            return out
    except Exception:
        pass
    return fetch_paxg(200)


def fetch_zec():
    """ZEC：海耶斯《Fear》里点名的「高 beta BTC」标的。Coinbase → Kraken"""
    for fn in (lambda: fetch_coinbase('ZEC-USD'), lambda: fetch_kraken('ZECUSD')):
        try:
            out = fn()
            if len(out) >= 30:
                return out
        except Exception:
            continue
    raise ValueError('ZEC 两个源都失败')


def fetch_paxg(n=200):
    """黄金替代（1 PAXG ≈ 1 盎司金）：Binance → Kraken → Coinbase"""
    for name, fn in (('binance', lambda: fetch_binance('PAXGUSDT', n)),
                     ('kraken', lambda: fetch_kraken('PAXGUSD')),
                     ('coinbase', lambda: fetch_coinbase('PAXG-USD'))):
        try:
            out = fn()
            if len(out) >= 30:
                GOLD_SRC['label'] = 'PAXG·' + {'binance': 'Binance', 'kraken': 'Kraken',
                                               'coinbase': 'Coinbase'}[name]
                return out
        except Exception:
            continue
    raise ValueError('PAXG 三个行情源全挂')


def fetch_gold(n=200):
    """雅虎 GC=F 日线收盘。免 key。"""
    rng = '2y' if n > 260 else '1y'
    url = 'https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=%s&interval=1d' % rng
    d = get_json(url, ua=UA_YAHOO)
    r = ((d.get('chart') or {}).get('result') or [None])[0]
    if not r:
        raise ValueError('yahoo chart 无 result')
    ts = r.get('timestamp') or []
    cl = ((r.get('indicators') or {}).get('quote') or [{}])[0].get('close') or []
    out = {}
    for t, c in zip(ts, cl):
        if c is None:
            continue
        out[datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%d')] = float(c)
    if len(out) < 30:
        raise ValueError('雅虎黄金返回 %d 行' % len(out))
    GOLD_SRC['label'] = 'GC=F'
    return out


KRE_FILE = os.path.join(DATA, 'liq-kre.json')


def fetch_kre(n=260):
    """区域银行 ETF（KRE）日线收盘：银行体系压力的最直接股价代理。
    Yahoo 会限流（429），所以带 2 小时本地缓存；失败沿用旧数据。"""
    cached = load_json(KRE_FILE, None) or {}
    if _cache_fresh('kre', 2) and cached.get('prices'):
        return {k: float(v) for k, v in cached['prices'].items()}
    url = 'https://query1.finance.yahoo.com/v8/finance/chart/KRE?range=1y&interval=1d'
    try:
        d = get_json(url, ua=UA_YAHOO)
    except Exception:
        if cached.get('prices'):
            return {k: float(v) for k, v in cached['prices'].items()}
        raise
    r = ((d.get('chart') or {}).get('result') or [None])[0]
    if not r:
        raise ValueError('yahoo KRE 无 result')
    ts = r.get('timestamp') or []
    cl = ((r.get('indicators') or {}).get('quote') or [{}])[0].get('close') or []
    out = {}
    for t, c in zip(ts, cl):
        if c is None:
            continue
        out[datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%d')] = float(c)
    if len(out) < 30:
        if cached.get('prices'):
            return {k: float(v) for k, v in cached['prices'].items()}
        raise ValueError('KRE 返回 %d 行' % len(out))
    write_json_atomic(KRE_FILE, {'prices': out,
                                 'updated': datetime.now(TZ).strftime('%m-%d %H:%M')})
    _cache_mark('kre')
    return out


def merge_prices(series, btc, gold, real10=None, dxy=None, ndx=None):
    prices = series.setdefault('prices', {})
    for day, v in (btc or {}).items():
        prices.setdefault(day, {})['btc'] = v
    for day, v in (gold or {}).items():
        prices.setdefault(day, {})['gold'] = v
    for day, v in (real10 or {}).items():
        prices.setdefault(day, {})['real10'] = v
    for day, v in (dxy or {}).items():
        prices.setdefault(day, {})['dxy'] = v
    for day, v in (ndx or {}).items():
        prices.setdefault(day, {})['ndx'] = v
    cut = (datetime.now(TZ).date() - timedelta(days=800)).isoformat()
    for day in [x for x in prices if x < cut]:
        del prices[day]
    return series


def last_price(prices, field):
    days = sorted(d for d in prices if prices[d].get(field) is not None)
    return prices[days[-1]][field] if days else None


def _utc_today():
    return datetime.now(timezone.utc).strftime('%Y-%m-%d')


def ret_over_closed(prices, field, n=20):
    """涨跌幅只算已收盘的日线：当天那根 K 线还没走完，拿它当端点会算出乱数
    （同一时刻不同源/不同抓取时点能差出 3 个百分点，2026-12-09 用户发现的 bug）"""
    today = _utc_today()
    days = sorted(d for d in prices if prices[d].get(field) is not None and d < today)
    if len(days) < n + 1:
        return None
    a, b = prices[days[-n - 1]][field], prices[days[-1]][field]
    return (b / a - 1) * 100 if a else None


def last_closed(prices, field):
    """最近一个已收盘日的 (日期, 收盘价)"""
    today = _utc_today()
    days = sorted(d for d in prices if prices[d].get(field) is not None and d < today)
    return (days[-1], prices[days[-1]][field]) if days else (None, None)


def ret_over(prices, field, n=20):
    """最近 n 个交易日的收益率（%）"""
    days = sorted(d for d in prices if prices[d].get(field) is not None)
    if len(days) < n + 1:
        return None
    a, b = prices[days[-n - 1]][field], prices[days[-1]][field]
    if not a:
        return None
    return (b / a - 1) * 100



# ---------------------------------------------------------------- 点阵图 / 新闻面

HAYES_FILE = os.path.join(DATA, 'liq-hayes.json')
HAYES_POS_FILE = os.path.join(DATA, 'liq-hayes-pos.json')
RPC_ETH = 'https://ethereum-rpc.publicnode.com'
TOKENS_ETH = {'UNI': '0x1f9840a85d5aF5bf1D1762F925BDADdC4201F984',
              'ENA': '0x57e114B691Db790C35207b2e685D4A43181e6061'}
# Lookonchain 帖里带的地址（feed 回滚后可能某条帖没有链接 → 用这个兜底，别把余额表整个丢掉）
HAYES_ADDR_FALLBACK = ('0xaE0316843710672EBC7452635010f96C8D08214D',)
TSY_FILE = os.path.join(DATA, 'liq-tsy.json')
RMP_SCHED_FILE = os.path.join(DATA, 'liq-rmp-sched.json')
RDE_URL = ('https://www.newyorkfed.org/medialibrary/Research/Interactives/Data/'
           'elasticity/download-data')
RDE_FILE = os.path.join(DATA, 'liq-rde.json')
RMP_PAGE = ('https://www.newyorkfed.org/markets/domestic-market-operations/'
            'monetary-policy-implementation/treasury-securities/'
            'treasury-securities-operational-details')
RMP_PAT = re.compile(
    r'(\d{1,2}/\d{1,2}/\d{4})\s*-\s*(\d{1,2}/\d{1,2}/\d{4})\s+'
    r'The Desk plans to conduct approximately \$([\d.]+) billion in reinvestment purchases and '
    r'(no reserve management purchases|an additional approximately \$([\d.]+) billion '
    r'in reserve management purchases)')
STMT_FILE = os.path.join(DATA, 'liq-statement.json')
TSY_API = 'https://markets.newyorkfed.org/api/tsy/purchases/results/summary/last/100.json'


def fetch_tsy_purchases():
    """纽约联储「Outright Bill Purchase」实际操作：RMP 的直观测（比周度 SOMA 快）
    注意：含到期再投资的滚动购买，不等于净扩表。"""
    if _cache_fresh('tsy', 6):
        cached = load_json(TSY_FILE, None) or {}
        if cached.get('ops'):
            return cached['ops']
    d = json.loads(http_get(TSY_API, timeout=20, retries=1).decode('utf-8', 'replace'))
    ops = (d.get('treasury') or {}).get('auctions') or []
    out = []
    for x in ops:
        amt = x.get('totalParAmtAccepted')
        out.append({'date': x.get('operationDate'), 'type': x.get('operationType'),
                    'amt': float(amt) if amt else None})
    out.sort(key=lambda o: o['date'] or '')
    write_json_atomic(TSY_FILE, {'ops': out})
    _cache_mark('tsy')
    return out


def parse_rmp_schedule(html_text):
    """解析官方操作周期表：每期「再投资购买」和「RMP 新增购买」计划金额（十亿美元）"""
    t = H.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ',
                     re.sub(r'<script.*?</script>|<style.*?</style>', '', html_text, flags=re.S))))
    out = []
    for m in RMP_PAT.finditer(t):
        rmp = 0.0 if m.group(4).startswith('no') else float(m.group(5))
        def iso(x):
            mm, dd, yy = x.split('/')
            return '%s-%02d-%02d' % (yy, int(mm), int(dd))
        out.append({'start': iso(m.group(1)), 'end': iso(m.group(2)),
                    'reinvest': float(m.group(3)), 'rmp': rmp})
    return out[:14]


def _xlsx_rows(data, sheet='xl/worksheets/sheet2.xml'):
    """纯 stdlib 读 xlsx：返回 [{列字母: 值}]（只处理值/inlineStr/共享字符串）"""
    import io
    import zipfile
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = []
    if 'xl/sharedStrings.xml' in z.namelist():
        ss = z.read('xl/sharedStrings.xml').decode('utf-8', 'ignore')
        shared = [re.sub(r'<[^>]+>', '', m).strip()
                  for m in re.findall(r'<si>(.*?)</si>', ss, re.S)]
    xml = z.read(sheet).decode('utf-8', 'ignore')
    rows = []
    for r in re.findall(r'<row[^>]*>(.*?)</row>', xml, re.S):
        rec = {}
        for m in re.finditer(r'<c r="([A-Z]+)\d+"([^>]*)>(.*?)</c>', r, re.S):
            col, attrs, inner = m.group(1), m.group(2), m.group(3)
            v = re.search(r'<v>([^<]*)</v>', inner)
            t = re.search(r'<is><t[^>]*>([^<]*)</t></is>', inner)
            if t is not None:
                rec[col] = t.group(1)
            elif v is not None:
                val = v.group(1)
                rec[col] = shared[int(val)] if 't="s"' in attrs and val else val
        rows.append(rec)
    return rows


def parse_rde_xlsx(data):
    """解析纽约联储 RDE 的 chart data xlsx → [{date, rde, lo95, hi95, lo68, hi68}]"""
    rows = _xlsx_rows(data)
    out = []
    for rec in rows:
        d = rec.get('A')
        try:
            serial = int(float(d))
            day = datetime(1899, 12, 30) + timedelta(days=serial)
        except (TypeError, ValueError):
            continue
        def f(col):
            try:
                return float(rec.get(col))
            except (TypeError, ValueError):
                return None
        main, lo, hi = f('B'), f('C'), f('D')
        if main is None or day.year < 2010:
            continue
        out.append({'date': day.strftime('%Y-%m-%d'), 'rde': main,
                    'lo95': lo, 'hi95': hi, 'lo68': f('E'), 'hi68': f('F')})
    return out


def fetch_rde():
    """纽约联储「准备金需求弹性」RDE：官方 xlsx（月更）。缓存 7 天"""
    cached = load_json(RDE_FILE, None) or {}
    if _cache_fresh('rde', 168) and cached.get('latest'):
        return cached
    try:
        raw = http_get(RDE_URL, timeout=40, retries=1,
                       ua='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
                          'Chrome/131 Safari/537.36')
        rows = parse_rde_xlsx(raw)
        if rows:
            data = {'latest': rows[-1], 'prev': rows[-2] if len(rows) > 1 else None,
                    'updated': datetime.now(TZ).strftime('%m-%d %H:%M')}
            write_json_atomic(RDE_FILE, data)
            _cache_mark('rde')
            return data
    except Exception:
        pass
    return cached


def fetch_nfci():
    """芝加哥联储金融条件指数 NFCI / ANFCI（FRED 周频；>0 偏紧、<0 偏松）"""
    return {'NFCI': fetch_fred('NFCI'), 'ANFCI': fetch_fred('ANFCI')}


def fetch_bank_assets():
    """《Santa Baby》水源③：美国商业银行总资产（FRED TLAACBW027SBOG，周，十亿美元）"""
    return fetch_fred('TLAACBW027SBOG')


def fetch_hkma_usd_deposits():
    """《Santa Baby》水源④：香港银行体系美元存款（HKMA 金融数据月报，百万港元）"""
    u = ('https://api.hkma.gov.hk/public/market-data-and-statistics/monthly-statistical-'
         'bulletin/banking/customer-deposits-by-currency?lang=en')
    raw = http_get(u, timeout=30, retries=1).decode('utf-8', 'replace')
    d = json.loads(raw)
    recs = ((d.get('result') or {}).get('records') or [])
    out = {}
    for r in recs:
        m = r.get('end_of_month')
        v = r.get('deposits_usd')
        if m and v is not None:
            out[m] = float(v)
    if len(out) < 5:
        raise ValueError('HKMA 美元存款只拿到 %d 个月' % len(out))
    return out


def fetch_rmp_schedule():
    """官方 RMP 计划（比「已执行结果」早，且能区分再投资 vs 新增 RMP）"""
    if _cache_fresh('rmp_sched', 6):
        cached = load_json(RMP_SCHED_FILE, None) or {}
        if cached.get('periods'):
            return cached
    h = http_get(RMP_PAGE, timeout=25, retries=1,
                 ua='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
                    'Chrome/131 Safari/537.36').decode('utf-8', 'replace')
    periods = parse_rmp_schedule(h)
    if not periods:
        return load_json(RMP_SCHED_FILE, None) or {}
    data = {'periods': periods, 'updated': datetime.now(TZ).strftime('%m-%d %H:%M'),
            'source': RMP_PAGE}
    write_json_atomic(RMP_SCHED_FILE, data)
    _cache_mark('rmp_sched')
    return data


def rpc_eth_call(method, params):
    """以太坊公共 RPC（免 key）"""
    body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}).encode()
    req = urllib.request.Request(RPC_ETH, data=body,
                                 headers={'Content-Type': 'application/json', 'User-Agent': UA})
    d = json.loads(urllib.request.urlopen(req, timeout=25).read())
    return d.get('result')


def erc20_balance(token, addr, dec=18):
    data = '0x70a08231' + addr[2:].lower().rjust(64, '0')
    r = rpc_eth_call('eth_call', [{'to': token, 'data': data}, 'latest'])
    return int(r, 16) / (10 ** dec) if r else None


HAYES_FULL_ERC20 = [
    ('EETH', '0x35fa164735182de50811e8e2e824cfb9b6118ac2', 18),
    ('WEETH', '0xcd5fe23c85820f7b72d0926fc9b05b43e359b7ee', 18),
    ('UNI', '0x1f9840a85d5af5bf1d1762f925bdaddc4201f984', 18),
    ('ENA', '0x57e114b691db790c35207b2e685d4a43181e6061', 18),
    ('USDC', '0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48', 6),
]
HYPER_EVM_RPC = 'https://rpc.hyperliquid.xyz/evm'
_CG_IDS = {'ETH': 'ethereum', 'EETH': 'ether-fi-staked-eth', 'WEETH': 'wrapped-eeth',
           'UNI': 'uniswap', 'ENA': 'ethena', 'HYPE': 'hyperliquid', 'USDC': 'usd-coin'}


def _rpc_json_url(url, method, params):
    body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}).encode()
    req = urllib.request.Request(url, data=body,
                                 headers={'Content-Type': 'application/json', 'User-Agent': UA})
    return json.loads(urllib.request.urlopen(req, timeout=25).read()).get('result')


def _hayes_full_holdings(addr):
    """Hayes ETH 主地址的 7 项全量持仓：链上余额（ETH/WETH系/UNI/ENA/USDC + HyperEVM HYPE）
    × CoinGecko 现价 → 每项 USD + 占比 + 合计。失败抛异常（上层用上次缓存）。"""
    amts = {}
    r = rpc_eth_call('eth_getBalance', [addr, 'latest'])
    if not r:
        raise ValueError('eth_getBalance 空')
    amts['ETH'] = int(r, 16) / 1e18
    for sym, token, dec in HAYES_FULL_ERC20:
        v = erc20_balance(token, addr, dec)
        if v is None:
            raise ValueError('balanceOf 空：' + sym)
        amts[sym] = v
    hb = _rpc_json_url(HYPER_EVM_RPC, 'eth_getBalance', [addr, 'latest'])
    if hb:
        amts['HYPE'] = int(hb, 16) / 1e18
    q = ('https://api.coingecko.com/api/v3/simple/price?ids='
         + ','.join(_CG_IDS.values()) + '&vs_currencies=usd')
    d = get_json(q) or {}
    items, total = [], 0.0
    for sym, amt in amts.items():
        px = (d.get(_CG_IDS[sym]) or {}).get('usd')
        if px is None:
            raise ValueError('CoinGecko 无价：' + sym)
        usd = amt * px
        total += usd
        items.append({'sym': sym, 'amount': amt, 'px': px, 'usd': usd})
    for it in items:
        it['pct'] = (it['usd'] / total * 100.0) if total else None
    items.sort(key=lambda x: -(x['usd'] or 0))
    return {'ts': datetime.now(TZ).strftime('%m-%d %H:%M'), 'total_usd': total,
            'items': items, 'address': addr}


HAYES_PAIRS = re.compile(r'\$([A-Za-z0-9]+)\s*\(\$([\d.,]+)\s*([KM]?)\)')
HAYES_ADDR = re.compile(r'0x[a-fA-F0-9]{40}')


def parse_hayes_posts(posts):
    """从 Lookonchain 的 Hayes 帖子里解析：买入/卖出明细 + 「过去一周汇总」+ 地址"""
    ops, weekly, addrs = [], {}, []
    for p in posts:
        txt = (p.get('text') or '')
        if 'Hayes' not in txt:
            continue
        for a in HAYES_ADDR.findall(txt):
            if a.lower() not in [x.lower() for x in addrs]:
                addrs.append(a)
        direction = 'sell' if re.search(r'\bsold\b', txt, re.I) else 'buy'
        # Lookonchain 一条推里常有两段：「bought another …（这一笔）」+「Since Dec 8, total of …（累计）」
        # 必须拆开：否则同一笔会被算两次（12-15 自查发现）
        mk = re.search(r'(since\s+[A-Z][a-z]{2}\s+\d+|over the past|past week|in the past)', txt, re.I)
        # 「bought another …」才是增量；「has bought … since Dec 8」整段是累计（12-16 帖）
        incr_style = bool(re.search(r'bought another|bought more', txt, re.I))
        if not mk:
            head, tail = txt, ''
        elif incr_style:
            head, tail = txt[:mk.start()], txt[mk.start():]
        else:
            head, tail = '', txt
        try:
            ts = parsedate_to_datetime(p.get('created_at') or '')
            day = ts.astimezone(TZ).strftime('%m-%d')
        except Exception:
            day = (p.get('created_at') or '')[:10]
        def _pairs(seg):
            out = []
            for sym, usd, unit in HAYES_PAIRS.findall(seg):
                try:
                    out.append((sym.upper(), float(usd.replace(',', '')) * {'K': 1e3, 'M': 1e6}.get(unit, 1)))
                except ValueError:
                    continue
            return out
        for sym, v in _pairs(head):                    # 这一笔增量
            if sym not in HAYES_SYMS:
                continue                               # 对冲帖里别人的币（SOL 等）不算
            ops.append({'day': day, 'sym': sym, 'usd': v, 'dir': direction,
                        'url': p.get('url') or ''})
        for sym, v in _pairs(tail):                    # 累计汇总（取最新一条的最大值）
            if sym not in HAYES_SYMS:
                continue
            weekly[sym] = max(weekly.get(sym, 0), v)
    ops.sort(key=lambda x: x['day'], reverse=True)
    return ops[:8], weekly, addrs


def fetch_hayes_positions():
    """他的链上持仓 + 近期买入（慢更：6 小时缓存）

    - 余额：直接读以太坊 UNI/ENA 的 balanceOf（公共 RPC，免 key）
    - 买入：解析 Lookonchain 「Hayes 买入」帖子（HYPE/ZEC 这类非 ERC20 只能靠新闻口径）
    """
    cached = load_json(HAYES_POS_FILE, None) or {}
    if _cache_fresh('hayes_pos', 6) and cached.get('updated'):
        return cached
    u = 'https://api.fxtwitter.com/2/profile/lookonchain/statuses?count=50'
    posts = []
    for attempt in range(3):          # fxtwitter 偶发 500，多试几次
        try:
            d = json.loads(http_get(u, timeout=20, retries=2, ua=UA_TW).decode('utf-8', 'replace'))
            posts = d.get('results') or []
            if posts:
                break
        except Exception:
            pass
        time.sleep(2 + attempt * 2)
    # fxtwitter 挂了也别直接 return：链上余额/全量持仓还能读，旧的 ops 照旧留
    ops, weekly, addrs = parse_hayes_posts(posts)
    # 合并旧缓存：fxtwitter 只回最近 20 条，Hayes 的帖一两天就滚出窗口（12-17 自查踩到）
    prev_addr = cached.get('addresses') or []
    for a in prev_addr:
        if a not in addrs:
            addrs.append(a)
    if not addrs:
        addrs = list(HAYES_ADDR_FALLBACK)
    seen_o = {(o.get('url'), o.get('day'), o.get('sym'), o.get('usd')) for o in ops}
    for o in (cached.get('ops') or []):
        k = (o.get('url'), o.get('day'), o.get('sym'), o.get('usd'))
        if k not in seen_o:
            ops.append(o); seen_o.add(k)
    ops.sort(key=lambda x: x.get('day') or '', reverse=True)
    for k, v in (cached.get('weekly') or {}).items():
        weekly[k] = max(weekly.get(k, 0), v)
    balances = {}
    for addr in addrs[:3]:
        for sym, token in TOKENS_ETH.items():
            try:
                v = erc20_balance(token, addr)
            except Exception:
                v = None
            if v:
                balances[sym] = balances.get(sym, 0) + v
    if not balances and cached.get('balances'):
        balances = cached['balances']       # RPC 失败时保留上次余额
    try:
        full = _hayes_full_holdings(addrs[0] if addrs else HAYES_ADDR_FALLBACK[0])
    except Exception:
        full = cached.get('full')           # 失败用上次快照（别把表清空）
    data = {'updated': datetime.now(TZ).strftime('%m-%d %H:%M'),
            'addresses': addrs[:3], 'ops': ops[:12], 'weekly': weekly,
            'balances': {k: round(v, 2) for k, v in balances.items()},
            'full': full}
    write_json_atomic(HAYES_POS_FILE, data)
    _cache_mark('hayes_pos')
    return data


HAYES_BUY_PAT = re.compile(r'send it|doubled|bought|buy|adding|accumul|stallions|ape|long\b|'
                            r'上仓位|加仓|买入', re.I)
HAYES_SELL_PAT = re.compile(r'sold|selling|trim|reduce|took profit|减仓|卖出|清仓', re.I)
HAYES_SYMS = ('ZEC', 'HYPE', 'UNI', 'ENA', 'BTC', 'ETH')


def _hayes_item(t, txt, src, bj):
    """把一条推文规整成条目：时间/原文/链接 + 动作类型（buy/sell/talk）"""
    kind = 'buy' if HAYES_BUY_PAT.search(txt) else ('sell' if HAYES_SELL_PAT.search(txt) else 'talk')
    iso = ''
    try:
        iso = parsedate_to_datetime(t.get('created_at') or '').astimezone(timezone.utc).isoformat()
    except Exception:
        pass
    return {'time': bj(t.get('created_at')), 'iso': iso, 'src': src,
            'text': txt[:220], 'url': t.get('url') or '', 'kind': kind,
            'syms': [x for x in HAYES_SYMS if re.search(r'\b%s\b' % x, txt)]}


STALLIONS = ('ZEC', 'HYPE', 'UNI', 'ENA')


def fetch_stallions():
    """他点名的四匹马（ZEC 已有）：HYPE/UNI/ENA 现价与 20/60 日涨跌，另算「自 12-12 加倍以来」

    Binance 日线；被 451 封锁时退 CoinGecko（免 key，偶发限流）。
    """
    out = {}
    for sym in STALLIONS:
        closes = {}
        try:
            u = ('https://api.binance.com/api/v3/klines?symbol=%sUSDT&interval=1d&limit=90' % sym)
            rows = get_json(u)
            for k in rows or []:
                day = datetime.fromtimestamp(k[0] / 1000, timezone.utc).strftime('%Y-%m-%d')
                closes[day] = float(k[4])
        except Exception:
            closes = {}
        if not closes:
            try:
                cg = {'HYPE': 'hyperliquid', 'UNI': 'uniswap', 'ENA': 'ethena'}[sym]
                d = get_json('https://api.coingecko.com/api/v3/coins/%s/market_chart'
                             '?vs_currency=usd&days=90&interval=daily' % cg)
                for ts, px in (d.get('prices') or []):
                    day = datetime.fromtimestamp(ts / 1000, timezone.utc).strftime('%Y-%m-%d')
                    closes[day] = float(px)
            except Exception:
                closes = {}
        if not closes:
            continue
        days = sorted(closes)
        px = closes[days[-1]]
        def ret(n):
            return ((px / closes[days[-1 - n]] - 1) * 100) if len(days) > n else None
        base = [d for d in days if d <= '2026-12-12']
        out[sym] = {'px': px, 'ret20': ret(20), 'ret60': ret(60),
                    'since_1212': ((px / closes[base[-1]] - 1) * 100) if base else None}
    return out


def fetch_hayes_activity():
    prev = load_json(HAYES_FILE, None) or {}
    if _cache_fresh('hayes', 2) and (prev.get('items') or []):
        return {'items': prev['items'], 'updated': prev.get('updated')}
    """Hayes 本人 X + Lookonchain 链上追踪：他的买入/加仓动作（0 key，走 fxtwitter）"""
    def tw(acct):
        # 不带 count 参数时 fxtwitter 偶发 500/404；带 count=50 稳定（2026-12-14 实测）
        u = 'https://api.fxtwitter.com/2/profile/%s/statuses?count=50' % acct
        d = json.loads(http_get(u, timeout=25, retries=2, ua=UA_TW).decode('utf-8', 'replace'))
        return d.get('results') or []

    def bj(ts):
        try:
            return parsedate_to_datetime(ts).astimezone(TZ).strftime('%m-%d %H:%M')
        except Exception:
            return (ts or '')[:16]

    items, seen = [], set()
    try:
        for t in tw('CryptoHayes')[:15]:
            txt = (t.get('text') or '').strip()
            if not txt or t.get('id') in seen:
                continue
            if re.search(r'testnet|RPC|validator|faucet', txt, re.I):
                continue          # 项目更新类，不是他的仓位动作
            if not re.search(r'bought|buy|doubled|accumul|added|RMP|printing|pivot|position|risk',
                             txt, re.I):
                continue
            seen.add(t.get('id'))
            items.append(_hayes_item(t, txt, '他本人 X', bj))
    except Exception:
        pass
    try:
        for t in tw('lookonchain')[:30]:
            txt = (t.get('text') or '').strip()
            if 'Hayes' not in txt or t.get('id') in seen:
                continue
            seen.add(t.get('id'))
            items.append(_hayes_item(t, txt, 'Lookonchain（链上）', bj))
    except Exception:
        pass
    if not items:
        prev = load_json(HAYES_FILE, None) or {}
        return {'items': prev.get('items') or [], 'updated': prev.get('updated')}
    # 与旧条目合并：feed 只回最近 20 条，老信号不能丢
    have = {i.get('url') for i in items if i.get('url')}
    for i in (prev.get('items') or []):
        if i.get('url') and i['url'] not in have:
            items.append(i); have.add(i['url'])
    items.sort(key=lambda x: x['time'], reverse=True)
    items = items[:12]
    stamp = datetime.now(TZ).strftime('%m-%d %H:%M')
    write_json_atomic(HAYES_FILE, {'updated': stamp, 'items': items})
    _cache_mark('hayes')
    return {'items': items, 'updated': stamp}



SEP_FILE = os.path.join(DATA, 'liq-sep.json')
DOTS_FILE = os.path.join(DATA, 'liq-dots.json')
NEWS_FILE = os.path.join(DATA, 'liq-news.json')
FOMC_CAL = 'https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm'
NEWS_API = 'https://api.eqn.news/public/v1/news'
SEP_YEARS = ('2026', '2027', '2028', '2029', 'longer')
# 硬关键词（直接相关） + 软关键词（流动性，但必须同时出现联储字样）
NEWS_KW = ('美联储', 'FOMC', '点阵图', '加息', '降息', '鲍威尔', 'Powell', '利率决议',
           'dot plot', 'rate cut', 'rate hike')
NEWS_KW_SOFT = ('流动性', 'liquidity')
NEWS_KW_CTX = ('美联储', 'FOMC', '联储', 'repo', 'SRF', 'RMP', '放水', '缩表')


CACHE_TS_FILE = os.path.join(DATA, 'liq-cache-ts.json')
_CAL_CACHE = {'ts': 0.0, 'html': ''}


def _cache_fresh(key, ttl_h):
    """跨轮次 TTL 判断：同一数据源没必要每轮都打"""
    try:
        d = load_json(CACHE_TS_FILE, {}) or {}
        ts = d.get(key)
        return bool(ts) and (datetime.now(timezone.utc).timestamp() - ts) < ttl_h * 3600
    except Exception:
        return False


def _cache_mark(key):
    try:
        d = load_json(CACHE_TS_FILE, {}) or {}
        d[key] = datetime.now(timezone.utc).timestamp()
        write_json_atomic(CACHE_TS_FILE, d)
    except Exception:
        pass


def fomc_cal_html(ttl=600, timeout=15):
    """FOMC 日历页：一轮里 statement/sep 都要用，缓存 10 分钟只抓一次"""
    now = time.time()
    if _CAL_CACHE['html'] and now - _CAL_CACHE['ts'] < ttl:
        return _CAL_CACHE['html']
    h = http_get(FOMC_CAL, timeout=timeout, retries=1).decode('utf-8', 'replace')
    _CAL_CACHE.update(ts=now, html=h)
    return h


def find_latest_sep():
    """从 FOMC 日历页找最新的 SEP 表格页：fomcprojtablYYYYMMDD.htm"""
    h = fomc_cal_html()
    m = re.findall(r'fomcprojtabl(\d{8})\.htm', h)
    if not m:
        return None, None
    d = max(m)
    return d, 'https://www.federalreserve.gov/monetarypolicy/fomcprojtabl%s.htm' % d


SEP_ROWS = (('rate', 'federal funds rate'),
            ('core_pce', 'core pce inflation'),
            ('pce', 'pce inflation'),
            ('unemp', 'unemployment rate'),
            ('gdp', 'change in real gdp'))


def parse_sep(html_text):
    """从 SEP 页 HTML 抠出各指标中位数（当期 + 上一期）。
    返回 {'rate': {'cur': [...], 'prev': [...]}, 'core_pce': {...}, ...}"""
    rows = re.findall(r'<tr[^>]*>(.*?)</tr>', html_text, re.S)

    def cells(r):
        return [H.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', c))).strip()
                for c in re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', r, re.S)]

    def nums(c):
        """取前 5 列中位数；空格子记 None（比如核心 PCE 的长期值不预测），遇到区间就停"""
        out = []
        for x in c[1:]:
            if len(out) == 5:
                break
            if x == '':
                out.append(None)
                continue
            if '–' in x or '-' in x:
                break
            try:
                out.append(float(x))
            except (TypeError, ValueError):
                break
        return out if len(out) == 5 else []

    found = {}
    for i, r in enumerate(rows):
        c = cells(r)
        if not c:
            continue
        low = c[0].lower()
        for key, label in SEP_ROWS:
            if low.startswith(label) and key not in found:
                cur = nums(c)
                prev = []
                if i + 1 < len(rows):
                    c2 = cells(rows[i + 1])
                    if c2 and 'september' in c2[0].lower():
                        prev = nums(c2)
                found[key] = {'cur': cur, 'prev': prev}
    return found or None


def fetch_statement():
    """最近一次 FOMC 决议：从日历页取最新 monetaryYYYYMMDDa.htm，解析动作/区间/票数"""
    cached = load_json(STMT_FILE, None) or {}
    if _cache_fresh('statement', 12) and cached.get('date'):
        return cached
    try:
        h = fomc_cal_html()
        ds = re.findall(r'monetary(\d{8})a\.htm', h)
        if not ds:
            return {}
        d = max(ds)
        st_prev = load_json(STMT_FILE, None) or {}
        if st_prev.get('date') == '%s-%s-%s' % (d[:4], d[4:6], d[6:]):
            _cache_mark('statement')
            return st_prev
        url = 'https://www.federalreserve.gov/newsevents/pressreleases/monetary%sa.htm' % d
        t = H.unescape(re.sub(r'\s+', ' ',
                              re.sub(r'<[^>]+>', ' ',
                                     http_get(url, timeout=15, retries=1).decode('utf-8', 'replace'))))
        ai_terms = [k for k in ('cyber', 'encryption', 'cryptograph', 'quantum',
                                'artificial intelligence')
                    if re.search(r'\b' + k, t, re.I)]
        act = ('加息' if re.search(r'raise the target range', t) else
               '降息' if re.search(r'lower the target range', t) else '维持')
        def to_num(x):
            m2 = re.match(r'^(\d+)(?:-(\d+)/(\d+))?$', x)
            if not m2:
                try:
                    return float(x)
                except Exception:
                    return x
            v = float(m2.group(1))
            if m2.group(2) and m2.group(3):
                v += float(m2.group(2)) / float(m2.group(3))
            return v
        rng = re.search(r'(\d+(?:-\d+/\d+)?)\s*(?:to|and)\s*(\d+(?:-\d+/\d+)?)\s*percent', t)
        vote = re.search(r'(\d+)\s*-\s*(\d+)\s+vote', t)
        st = {'date': '%s-%s-%s' % (d[:4], d[4:6], d[6:]),
                'action': act,
                'range': [to_num(rng.group(1)), to_num(rng.group(2))] if rng else None,
                'vote': '%s-%s' % (vote.group(1), vote.group(2)) if vote else None,
           'ai_mention': bool(ai_terms), 'ai_terms': ai_terms,
           'url': url}
        write_json_atomic(STMT_FILE, st)
        _cache_mark('statement')
        return st
    except Exception:
        return {}


def fetch_sep():
    """抓最新 SEP（含决议日）。两个月内没新发布就用缓存，避免每轮重复打联邦储备站点。"""
    cached = load_json(SEP_FILE, None) or {}
    if _cache_fresh('sep', 12) and cached.get('medians'):
        return cached
    try:
        d, url = find_latest_sep()
    except Exception:
        d, url = None, None
    if not d:
        return cached
    if cached.get('release') == d and cached.get('medians') and cached.get('indicators'):
        return cached   # 缓存里要有完整指标（老缓存缺 indicators 时会重抓）
    data = {'release': '%s-%s-%s' % (d[:4], d[4:6], d[6:])}
    try:
        h = http_get(url, timeout=20, retries=1).decode('utf-8', 'replace')
        ind = parse_sep(h)
        if ind and ind.get('rate', {}).get('cur'):
            data['indicators'] = ind
            data['medians'] = dict(zip(SEP_YEARS, ind['rate']['cur']))
            if ind['rate'].get('prev'):
                data['prev_medians'] = dict(zip(SEP_YEARS, ind['rate']['prev']))
            data['source'] = url
            write_json_atomic(SEP_FILE, data)
            if ind.get('rate', {}).get('cur'):
                _cache_mark('sep')
            return data
    except Exception:
        pass
    if cached.get('medians'):
        return cached
    return data


def fetch_news(limit=5, hours=72):
    """方程式新闻：最近 72 小时内与联储/流动性相关的条目（公共 REST，免 key）"""
    import urllib.parse
    prev = load_json(NEWS_FILE, None) or {}
    if _cache_fresh('news', 3) and (prev.get('items') or []):
        return prev['items']
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    seen, out = set(), []
    for q in ('美联储', '加息', '流动性'):
        try:
            u = '%s?query=%s&limit=20' % (NEWS_API, urllib.parse.quote(q))
            d = json.loads(http_get(u, ua=UA_FRED, timeout=15, retries=1).decode('utf-8', 'replace'))
        except Exception:
            continue
        for it in d.get('items') or []:
            no = it.get('no')
            if not no or no in seen:
                continue
            try:
                ts = datetime.strptime(it['time'][:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc)
            except Exception:
                continue
            if ts < cutoff:
                continue
            zh = (it.get('zh') or '').strip()
            hard = any(k in zh for k in NEWS_KW)
            soft = any(k in zh for k in NEWS_KW_SOFT) and any(k in zh for k in NEWS_KW_CTX)
            if not (hard or soft):
                continue
            seen.add(no)
            out.append({'no': no, 'time': ts.astimezone(TZ).strftime('%m-%d %H:%M'),
                        'zh': zh[:160], 'url': it.get('url') or ''})
    out.sort(key=lambda x: x['time'], reverse=True)
    out = out[:limit]
    try:
        prev = load_json(NEWS_FILE, None)
        if out or not prev:
            write_json_atomic(NEWS_FILE, {'updated': datetime.now(TZ).strftime('%m-%d %H:%M'),
                                          'items': out})
            _cache_mark('news')
    except Exception:
        pass
    return out


# ---------------------------------------------------------------- 序列合并

def empty_series():
    return {'daily': {}, 'weekly': {}, 'updated': None}


def merge_series(series, srf, sofr, effr, obfr, iorb, rrp, wres, wtga, soma):
    daily = series.setdefault('daily', {})
    weekly = series.setdefault('weekly', {})

    for day, rec in srf.items():
        daily.setdefault(day, {}).update(srf=rec['srf'], srf_ex_sve=rec['srf_ex_sve'],
                                         srf_ops=rec['ops'])
    for day, rec in sofr.items():
        daily.setdefault(day, {})['sofr'] = rec['rate']
        daily[day]['sofr_p99'] = rec['p99']
    for day, rec in effr.items():
        daily.setdefault(day, {})['effr'] = rec['rate']
    for day, rec in obfr.items():
        daily.setdefault(day, {})['obfr'] = rec['rate']
    for day, v in iorb.items():
        try:
            if datetime.strptime(day, '%Y-%m-%d').weekday() >= 5:   # 周六/周日
                continue
        except ValueError:
            pass
        daily.setdefault(day, {})['iorb'] = v
    for day, v in rrp.items():                      # RRPONTSYD 单位：十亿美元
        daily.setdefault(day, {})['rrp'] = v * 1e9

    for day, v in wres.items():                     # WRESBAL 单位：百万美元
        weekly.setdefault(day, {})['reserves'] = v * 1e6
    for day, v in wtga.items():                     # WTREGEN 单位：百万美元
        weekly.setdefault(day, {})['tga'] = v * 1e6
    for day, rec in soma.items():
        weekly.setdefault(day, {}).update(bills=rec['bills'], soma_total=rec['total'])

    series['updated'] = datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S')
    return series


def prune(series, keep_days=1500):
    """丢掉过老的记录，避免文件无限长（默认留 4 年）。"""
    cut = (datetime.now(TZ).date() - timedelta(days=keep_days)).isoformat()
    # 序列日期按美东交易日，清理「未来」也要用美东今天（否则北京周六会把周五的行当未来）
    today = et_today()
    for key in ('daily', 'weekly'):
        d = series.get(key) or {}
        for day in [x for x in d if x < cut or x > today]:   # 未来日期是脏数据，清掉
            del d[day]
    for key in ('daily',):
        d = series.get(key) or {}
        for day in list(d):
            try:
                wd = datetime.strptime(day, '%Y-%m-%d').weekday()
            except ValueError:
                continue
            rec = d[day]
            if wd >= 5 and rec.get('srf') is None and rec.get('sofr') is None:
                del d[day]      # 周末只有 IORB 的空行（FRED 日频序列会发周末值）


# ---------------------------------------------------------------- 规则引擎

def last_n(daily, n):
    keys = sorted(daily)
    return keys[-n:] if keys else []


def value_at(daily, day, field, lookback=7):
    """取某日字段；缺失时向回找（节假日/未发布），找不到返回 None。"""
    keys = sorted(daily)
    idx = keys.index(day) if day in keys else len(keys)
    for d in reversed(keys[:idx + 1][-lookback:]):
        v = daily[d].get(field)
        if v is not None:
            return v, d
    return None, None


def percentile(vals, q):
    if not vals:
        return None
    s = sorted(vals)
    if len(s) == 1:
        return s[0]
    pos = q * (len(s) - 1)
    lo, hi = int(pos), min(int(pos) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def evaluate(series, cfg):
    """返回 {light, rules:[{id, level, text, value}], metrics:{}, data_date}"""
    daily = series.get('daily') or {}
    weekly = series.get('weekly') or {}
    if not daily:
        return {'light': 'grey', 'rules': [], 'metrics': {}, 'data_date': None}

    # 只用"有 SRF 或 SOFR"的日子（IORB 连周末都有值，会把周末算成交易日）
    days = sorted(d for d in daily
                  if daily[d].get('srf') is not None or daily[d].get('sofr') is not None)
    if not days:
        return {'light': 'grey', 'rules': [], 'metrics': {}, 'data_date': None}
    today = days[-1]
    rules, metrics = [], {}

    srf = daily[today].get('srf')
    if srf is None:
        srf, srf_day = value_at(daily, today, 'srf')
        srf_src = srf_day
    else:
        srf_src = today
    metrics['srf'] = srf
    metrics['srf_date'] = srf_src

    win = max(1, int(cfg.get('srf_window', 5)))
    wpts = [(d, daily[d]['srf']) for d in days if daily[d].get('srf') is not None][-win:]
    if wpts:
        srf_max_date, srf_max = max(wpts, key=lambda x: (x[1], x[0]))
    else:
        srf_max, srf_max_date = None, None
    metrics['srf_window'] = win
    metrics['srf_max'] = srf_max
    metrics['srf_max_date'] = srf_max_date
    srf_stale = False
    # 注意：断流要按「最新有数据的日子」算，不能按 5 日窗口的峰值日
    # （峰值过去 3 天就误报断流——2026-12-05 凌晨那次误报就是这么来的）
    srf_age = None
    if srf_src:
        try:
            # 用墙钟（北京日期）算，而不是用序列里最后一个交易日：
            # 否则 SRF 和 SOFR 一起断供时，days[-1] 也跟着停在老日期，永远算不出断流
            srf_age = (datetime.now(TZ).date() - parse_date(srf_src)).days
            srf_stale = srf_age > 7
        except Exception:
            pass
    metrics['srf_latest'] = srf_src
    # 最新一天是否只跑了上午场（下午场结果北京次日凌晨才出），避免把半场数据当全天
    metrics['srf_partial'] = bool(srf_src and srf_src == today
                                  and (daily[today].get('srf_ops') or 0) < 2)
    metrics['srf_stale'] = srf_stale
    metrics['srf_age'] = srf_age
    # 净流动性（Net Liquidity = Fed Assets − TGA − ON RRP）：审计报告建议的「变化速度」视角
    _fa = series.get('fed_assets') or {}
    _rrp_daily = [(d, daily[d]['rrp']) for d in sorted(daily) if daily[d].get('rrp') is not None]
    _nl = {}
    for d in sorted(weekly):
        fa = _fa.get(d)
        if fa is None:
            prev = [x for x in _fa if x <= d]
            fa = _fa[max(prev)] if prev else None
        tga = weekly[d].get('tga')
        if fa is None or tga is None:
            continue
        rp = [v for dd, v in _rrp_daily if dd <= d]
        rrp = rp[-1] if rp else 0.0
        _nl[d] = (fa - tga - rrp) / 1e12          # 万亿美元
    if _nl:
        _ks = sorted(_nl)
        metrics['netliq'] = _nl[_ks[-1]]
        metrics['netliq_date'] = _ks[-1]
        for w, key in ((4, 'netliq_4w'), (13, 'netliq_13w'), (26, 'netliq_26w')):
            if len(_ks) > w:
                metrics[key] = _nl[_ks[-1]] - _nl[_ks[-1 - w]]
            else:
                metrics[key] = None

    # 金融条件（NFCI/ANFCI，周频，负=偏松）与准备金需求弹性（RDE，月更）
    _nf = series.get('nfci') or {}
    for _k in ('NFCI', 'ANFCI'):
        _d = _nf.get(_k) or {}
        if _d:
            _ks = sorted(_d)
            metrics[_k.lower()] = _d[_ks[-1]]
            metrics[_k.lower() + '_date'] = _ks[-1]
            metrics[_k.lower() + '_4w'] = (_d[_ks[-1]] - _d[_ks[-5]]) if len(_ks) > 4 else None
            metrics[_k.lower() + '_13w'] = (_d[_ks[-1]] - _d[_ks[-14]]) if len(_ks) > 13 else None
    _rde = series.get('rde') or {}
    if _rde.get('latest'):
        _l = _rde['latest']
        metrics['rde'] = _l['rde']
        metrics['rde_date'] = _l['date']
        metrics['rde_lo'] = _l.get('lo95')
        metrics['rde_hi'] = _l.get('hi95')
        metrics['rde_sig'] = (None if _l.get('lo95') is None or _l.get('hi95') is None
                              else (_l['lo95'] > 0 or _l['hi95'] < 0))

    # 《Santa Baby》(12-15) 的四个水源：联储总资产 / TGA / 银行总资产 / 香港美元存款
    _fa2 = series.get('fed_assets') or {}
    if _fa2:
        _fk = sorted(_fa2)
        metrics['walcl'] = _fa2[_fk[-1]]
        metrics['walcl_date'] = _fk[-1]
        if len(_fk) > 1:
            metrics['walcl_wow'] = _fa2[_fk[-1]] - _fa2[_fk[-2]]
    _tgas = [(d, weekly[d]['tga']) for d in sorted(weekly) if weekly[d].get('tga') is not None]
    if len(_tgas) >= 2:
        metrics['tga_wow'] = _tgas[-1][1] - _tgas[-2][1]
        metrics['tga_prev_date'] = _tgas[-2][0]
    _ba2 = series.get('bank_assets') or {}
    if _ba2:
        _bk = sorted(_ba2)
        metrics['bank_assets'] = _ba2[_bk[-1]]
        metrics['bank_assets_date'] = _bk[-1]
        metrics['bank_assets_4w'] = (_ba2[_bk[-1]] - _ba2[_bk[-5]]) if len(_bk) > 4 else None
        metrics['bank_assets_13w'] = (_ba2[_bk[-1]] - _ba2[_bk[-14]]) if len(_bk) > 13 else None
    _hk = series.get('hkma_usd') or {}
    if _hk:
        _hk = dict(sorted(_hk.items()))
        _hks = list(_hk)
        metrics['hkma_usd'] = _hk[_hks[-1]]
        metrics['hkma_usd_month'] = _hks[-1]
        metrics['hkma_usd_mom'] = (_hk[_hks[-1]] - _hk[_hks[-2]]) if len(_hks) > 1 else None
        if len(_hks) > 12:
            metrics['hkma_usd_yoy'] = _hk[_hks[-1]] - _hk[_hks[-13]]
    if metrics.get('reserves') and metrics.get('iorb'):
        metrics['iorb_bill'] = metrics['reserves'] * metrics['iorb'] / 100.0

    # 海耶斯本人的买入动作（他发推「Send It / doubled / bought」时记一条信号，供提醒 + 页面上屏）
    _stall = series.get('stallions') or {}
    if _stall:
        metrics['stallions'] = _stall
    _hay = [i for i in (series.get('hayes') or []) if i.get('kind') == 'buy' and i.get('iso')]
    if _hay:
        _latest = max(_hay, key=lambda i: i['iso'])
        try:
            _age = (datetime.now(timezone.utc)
                    - datetime.fromisoformat(_latest['iso'])).total_seconds() / 86400
        except Exception:
            _age = 99
        if _age <= 3:
            metrics['hayes_signal'] = _latest

    metrics['statement'] = series.get('statement') or {}
    metrics['sep'] = series.get('sep') or {}

    # 近一年 SRF 分位（只用有操作的交易日）
    hist = [daily[d]['srf'] for d in days[-260:] if daily[d].get('srf') is not None]
    p90 = percentile(hist, cfg['srf_stress_pct'])
    metrics['srf_p90'] = p90

    # 只有同一天同时有 SOFR 和 IORB 才能相减（两者发布节奏不同，混用日期会算出不存在的利差）
    both = [d for d in days
            if daily[d].get('sofr') is not None and daily[d].get('iorb') is not None]
    sp_day = both[-1] if both else None
    sofr = daily[sp_day].get('sofr') if sp_day else None
    iorb = daily[sp_day].get('iorb') if sp_day else None
    spread_bp = round((sofr - iorb) * 100, 1) if sp_day else None
    metrics['sofr'] = sofr
    metrics['iorb'] = iorb
    metrics['spread_bp'] = spread_bp
    metrics['spread_date'] = sp_day
    metrics['effr'] = daily[sp_day].get('effr') if sp_day else None
    metrics['sofr_p99'] = daily[sp_day].get('sofr_p99') if sp_day else None

    pct_hit = (p90 is not None and srf_max is not None and
               srf_max >= p90 and srf_max >= cfg['srf_floor'])
    if srf_max is not None and (srf_max >= cfg['srf_stress_abs'] or pct_hit):
        why = ('≥%.0f亿' % (cfg['srf_stress_abs'] / 1e8)
               if srf_max >= cfg['srf_stress_abs'] else '≥近一年90分位')
        rules.append({'id': 'SRF_STRESS', 'level': 'warn',
                      'text': 'SRF 近%d日峰值 %.0f 亿（%s，%s；最新 %s%s）'
                              % (win, srf_max / 1e8, why, srf_max_date, fmt_yi(srf),
                                 '，仅上午场' if metrics.get('srf_partial') else ''),
                      'value': srf_max})
    if spread_bp is not None and spread_bp >= cfg['spread_stress_bp']:
        rules.append({'id': 'SPREAD_STRESS', 'level': 'warn',
                      'text': 'SOFR %.2f%% − IORB %.2f%% = +%.1fbp' % (sofr, iorb, spread_bp),
                      'value': spread_bp})

    # 缓冲垫
    wkeys = sorted(weekly)
    reserves = tga = bills = None
    bills_prev = None
    bills_day = bills_prev_day = None
    soma_now = soma_prev = None
    if wkeys:
        reserves, _ = value_at_weekly(weekly, wkeys, 'reserves')
        tga, _ = value_at_weekly(weekly, wkeys, 'tga')
        bills, bills_day = value_at_weekly(weekly, wkeys, 'bills')
        idx = wkeys.index(bills_day) if bills_day in wkeys else -1
        if idx > 0:
            for d in reversed(wkeys[:idx]):
                if weekly[d].get('bills') is not None:
                    bills_prev, bills_prev_day = weekly[d]['bills'], d
                    break
            for d in reversed(wkeys[:idx]):
                if weekly[d].get('soma_total') is not None:
                    soma_prev = weekly[d]['soma_total']
                    break
        soma_now = weekly[bills_day].get('soma_total') if bills_day else None
    rrp, _ = value_at(daily, today, 'rrp')
    metrics.update(reserves=reserves, tga=tga, bills=bills, bills_prev=bills_prev, rrp=rrp,
                   bills_day=bills_day)

    # 周度数据超过 21 天没更新 → 视为不可用，避免拿旧数当现状
    weekly_stale = False
    if wkeys:
        try:
            gap = (parse_date(today) - parse_date(wkeys[-1])).days
            if gap > 21:
                weekly_stale = True
        except Exception:
            weekly_stale = True
    metrics['weekly_stale'] = weekly_stale
    if weekly_stale:
        reserves = None
        bills_wow = None

    buffer_thin = (not weekly_stale and reserves is not None and
                   reserves < cfg['reserves_low'] and
                   rrp is not None and rrp < cfg['rrp_low'])
    metrics['buffer_thin'] = buffer_thin
    if buffer_thin:
        # 注意：这是「背景」（枪已上膛），本身不构成事件。RRP 见底是结构性的，
        # 如果拿它当触发条件，灯会永远黄、永远没信息量。
        rules.append({'id': 'BUFFER_THIN', 'level': 'info',
                      'text': '缓冲已耗尽：准备金 %.2f 万亿 < %.1f 万亿，RRP 仅 %.0f 亿（背景）' %
                              (reserves / 1e12, cfg['reserves_low'] / 1e12, rrp / 1e8),
                      'value': reserves})

    prices = series.get('prices') or {}
    metrics['gold_px'] = last_price(prices, 'gold')
    metrics['gold_src'] = GOLD_SRC['label'] or 'GC=F'
    metrics['btc_px'] = last_price(prices, 'btc')
    metrics['gold_ret20'] = ret_over_closed(prices, 'gold', 20)
    metrics['btc_ret20'] = ret_over_closed(prices, 'btc', 20)
    metrics['gold_ret60'] = ret_over_closed(prices, 'gold', 60)
    metrics['btc_ret60'] = ret_over_closed(prices, 'btc', 60)
    # 记录价格对应的收盘日，页面标明「价格截至」，避免把盘中价当收盘价
    pd_g = last_closed(prices, 'gold')[0]
    pd_b = last_closed(prices, 'btc')[0]
    metrics['price_closed_date'] = max(x for x in (pd_g, pd_b) if x) if (pd_g or pd_b) else None
    metrics['real10'] = last_price(prices, 'real10')
    metrics['dxy'] = last_price(prices, 'dxy')
    metrics['kre_px'] = last_price(prices, 'kre')
    metrics['kre_ret20'] = ret_over_closed(prices, 'kre', 20)
    metrics['kre_ret60'] = ret_over_closed(prices, 'kre', 60)
    _kr = [(d, prices[d]['kre']) for d in sorted(prices) if prices[d].get('kre') is not None]
    if _kr:
        _kv = [v for _, v in _kr]
        _hi, _lo = max(_kv), min(_kv)
        metrics['kre_hi_gap'] = (metrics['kre_px'] / _hi - 1) * 100 if metrics['kre_px'] else None
        metrics['kre_low_gap'] = (metrics['kre_px'] / _lo - 1) * 100 if metrics['kre_px'] else None
    metrics['real10_date'] = last_closed(prices, 'real10')[0]
    metrics['dxy_date'] = last_closed(prices, 'dxy')[0]
    metrics['real10_chg20'] = ret_over_closed(prices, 'real10', 20)
    metrics['dxy_chg20'] = ret_over_closed(prices, 'dxy', 20)

    tsy = series.get('tsy') or []
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=7)).isoformat()
    recent = [o for o in tsy if (o.get('date') or '') >= cutoff and o.get('amt')]
    metrics['tsy_7d_amt'] = sum(o['amt'] for o in recent) if recent else None
    metrics['tsy_7d_max'] = max((o['amt'] for o in recent), default=None)
    metrics['tsy_7d_n'] = len(recent) if recent else 0
    metrics['tsy_last'] = (tsy[-1] if tsy else None)
    rp = ((series.get('rmp_sched') or {}).get('periods') or [])
    if rp:
        metrics['rmp_period'] = rp[0]
        metrics['rmp_prev'] = rp[1] if len(rp) > 1 else None
        # 本期（公告周期）开始后实际成交了多少笔 / 多少亿美元（执行口径）
        _ex = [o for o in tsy if (o.get('date') or '') >= (rp[0].get('start') or '') and o.get('amt')]
        metrics['rmp_exec_n'] = len(_ex)
        metrics['rmp_exec_amt'] = sum(o['amt'] for o in _ex) if _ex else 0

    # ===== 官方 RMP 公告：比「已执行结果」更早、也是海耶斯「恢复买债」的直接证据 =====
    cur_rmp = (metrics.get('rmp_period') or {}).get('rmp')
    prev_rmp = (metrics.get('rmp_prev') or {}).get('rmp')
    rmp_announced = bool(cur_rmp and cur_rmp > 0)
    if cur_rmp and cur_rmp > 0:
        per = metrics['rmp_period']
        restart = (prev_rmp is not None and prev_rmp == 0)
        rules.append({'id': 'RMP_RESTART', 'level': 'trigger' if restart else 'info',
                      'text': '纽约联储公告%sRMP：%s—%s 计划额外购买约 %.0f 亿美元短债'
                              '（同期再投资 %.0f 亿）%s'
                              % ('重启' if restart else '继续',
                                 per['start'], per['end'], cur_rmp * 10, per['reinvest'] * 10,
                                 '；上期 RMP 为 0 → 海耶斯的「恢复买债」条件成立' if restart else ''),
                      'value': cur_rmp * 1e9})
    metrics['zec_px'] = last_price(prices, 'zec')
    metrics['zec_ret20'] = ret_over_closed(prices, 'zec', 20)
    metrics['zec_ret60'] = ret_over_closed(prices, 'zec', 60)
    metrics['ndx_px'] = last_price(prices, 'ndx')
    metrics['ndx_ret20'] = ret_over_closed(prices, 'ndx', 20)

    # 跨资产「20 日」必须同一时间截面：gold/BTC 7×24 到 12-15，纳指（FRED）只到 12-11 → 窗口差 4 天。
    # 取三者都有数据的最后一天为 asof，对齐后再比较（2026-12-15 自查发现）。
    _asofs = []
    for _f in ('gold', 'btc', 'ndx'):
        _ds = [d for d in prices if prices[d].get(_f) is not None and d < _utc_today()]
        if _ds:
            _asofs.append(max(_ds))
    if len(_asofs) == 3:
        _asof = min(_asofs)
        metrics['div_asof'] = _asof
        for _f, _key in (('gold', 'div_gold20'), ('btc', 'div_btc20'), ('ndx', 'div_ndx20')):
            _ds = sorted(d for d in prices if prices[d].get(_f) is not None and d <= _asof)
            if len(_ds) > 20:
                metrics[_key] = (prices[_ds[-1]][_f] / prices[_ds[-21]][_f] - 1) * 100
    metrics['ndx_ret60'] = ret_over_closed(prices, 'ndx', 60)

    def series_stats(field):
        ds = [d for d in prices if prices[d].get(field) is not None]
        if not ds:
            return None, None
        cut = (datetime.now(TZ).date() - timedelta(days=365)).isoformat()
        yr = [d for d in ds if d >= cut]
        hi = max(prices[d][field] for d in yr) if yr else None
        px = prices[ds[-1]][field]
        return px, ((px / hi - 1) * 100 if hi else None)

    for f in ('gold', 'btc', 'ndx'):
        px, gap = series_stats(f)
        metrics[f + '_hi_gap'] = gap

    ndays = sorted(d for d in prices if prices[d].get('ndx') is not None)
    m3 = [d for d in ndays if d.startswith('2026-03')]
    if m3:
        metrics['ndx_mar_low'] = min(prices[d]['ndx'] for d in m3)
    elif cfg.get('ndx_mar_low_override'):
        metrics['ndx_mar_low'] = cfg['ndx_mar_low_override']
    if FOMC_DATES:
        try:
            metrics['fomc_days'] = (parse_date(FOMC_DATES[0]) - datetime.now(TZ).date()).days
        except Exception:
            pass

    # 周增：如果两条周度记录间隔 > 10 天（中间缺周），折算成「每周」再比阈值
    bills_wow, bills_weeks = None, 1
    if not weekly_stale and bills is not None and bills_prev is not None:
        try:
            gap = (parse_date(bills_day) - parse_date(bills_prev_day)).days
        except Exception:
            gap = 7
        weeks = max(1, int(round(gap / 7.0)))
        if 4 <= gap <= 60:
            bills_wow = (bills - bills_prev) / weeks
            bills_weeks = weeks
    metrics['bills_wow'] = bills_wow
    metrics['bills_weeks'] = bills_weeks
    soma_wow = (soma_now - soma_prev) if (soma_now and soma_prev) else None
    metrics['soma_wow'] = soma_wow

    rmp_started = bills_wow is not None and bills_wow >= cfg['bills_purchase_wow']
    if rmp_started:
        if soma_wow is not None and soma_wow < 0:
            why = '但 SOMA 总量在降 → 更像到期再投资，需核对联储购买公告'
        elif soma_wow is not None:
            why = '同时 SOMA 总量在升 → 更像真的扩表买债'
        else:
            why = '需核对联储购买公告确认是 RMP 还是再投资'
        rules.append({'id': 'BILLS_PURCHASE', 'level': 'trigger',
                      'text': 'SOMA 短债周增 %s%s（%s）'
                              % (fmt_syi(bills_wow),
                                 '' if bills_weeks == 1 else '（%d 周折算）' % bills_weeks,
                                 why),
                      'value': bills_wow})

    # RMP 直观测：单笔 ≥ 100 亿，明显超过日常滚动购买（17–36 亿/笔）→ 可能是新一轮 RMP 加码
    _mx = metrics.get('tsy_7d_max')
    if _mx and _mx >= 10e9:
        rules.append({'id': 'RMP_OPS', 'level': 'info',
                      'text': '纽约联储单笔短债购买 %.0f 亿，超过日常滚动规模（17–36 亿/笔）'
                              % (_mx / 1e8),
                      'value': _mx})

    # 海耶斯本人发买入信号（这是整个面板要等的「下场」动作，不是联储信号，所以不改灯）
    _hs = metrics.get('hayes_signal')
    if _hs:
        rules.append({'id': 'HAYES_BUY', 'level': 'signal',
                      'text': '海耶斯买入信号（%s · %s）：「%s」——他点名的标的：%s'
                              % (_hs.get('time') or '—', _hs.get('src') or '—',
                                 (_hs.get('text') or '').replace('\n', ' ')[:120],
                                 '、'.join(_hs.get('syms') or []) or '未提具体标的'),
                      'value': 0})

    # 准备金需求弹性（RDE）：95% 区间不含 0 = 准备金开始对利率有推力 → 从「充裕」转向「充足/稀缺」
    if metrics.get('rde_sig'):
        rules.append({'id': 'RDE_TIGHT', 'level': 'warn',
                      'text': '准备金需求弹性 RDE %+.2f，95%% 区间 [%+.2f, %+.2f] 不含 0 —— '
                              '可能从「充裕(abundant)」转向「充足(ample)」（不等于已稀缺 scarce）'
                              % (metrics.get('rde') or 0, metrics.get('rde_lo') or 0,
                                 metrics.get('rde_hi') or 0),
                      'value': metrics.get('rde')})
    _nf4 = metrics.get('nfci_4w')
    if _nf4 is not None and abs(_nf4) >= 0.10:
        rules.append({'id': 'NFCI_CHG', 'level': 'info',
                      'text': '金融条件 NFCI 4 周 %+.2f（%s）—— %s'
                              % (_nf4, '转紧' if _nf4 > 0 else '转松',
                                 '融资条件在收紧' if _nf4 > 0 else '融资条件在改善'),
                      'value': _nf4})

    # 区域银行（KRE）：银行股先跌时，说明资金压力已经在股价里定价（不改灯，供确认）
    _k20, _klow = metrics.get('kre_ret20'), metrics.get('kre_low_gap')
    if _k20 is not None and _k20 <= -8:
        rules.append({'id': 'KRE_STRESS', 'level': 'info',
                      'text': '区域银行 ETF 20 日 %+.1f%%（KRE %.1f）%s——银行风险偏好的市场代理'
                              '（同时受地产、存款、盈利影响，非准备金压力直接度量）'
                              % (_k20, metrics.get('kre_px') or 0,
                                 '，且距 1 年低点仅 %+.1f%%' % _klow if (_klow is not None and _klow <= 2) else ''),
                      'value': _k20})

    # ===== 海耶斯 12-02《黄仁勋福音》追加规则 =====
    ndx, mar = metrics.get('ndx_px'), metrics.get('ndx_mar_low')
    if ndx is not None and mar is not None and ndx <= mar:
        rules.append({'id': 'EQ_BLOOD', 'level': 'warn',
                      'text': '纳指 %.0f 跌破 3 月低点 %.0f（海耶斯的「逼宫线」：'
                              '他认为只有跌破这里联储才会恐慌）' % (ndx, mar),
                      'value': ndx})
    g20 = metrics.get('div_gold20', metrics.get('gold_ret20'))
    b20 = metrics.get('div_btc20', metrics.get('btc_ret20'))
    n20 = metrics.get('div_ndx20', metrics.get('ndx_ret20'))
    best, who = None, ''
    if g20 is not None and (b20 is None or g20 >= b20):
        best, who = g20, '金'
    elif b20 is not None:
        best, who = b20, '币'
    # 第二轮审计建议：区分「金领先 / 币领先 / 两者同时」
    _gok = g20 is not None and g20 >= cfg['diverge_gold_pct']
    _bok = b20 is not None and b20 >= cfg['diverge_gold_pct']
    if _gok and _bok:
        who = '金与币同时'
    if best is not None and n20 is not None and best >= cfg['diverge_gold_pct'] \
            and n20 <= cfg['diverge_ndx_pct']:
        rules.append({'id': 'DIVERGENCE', 'level': 'signal',
                      'text': '相对强弱背离（%s领先，统一截至 %s）：金 20 日 %s、币 %s、纳指 %s —— '
                              '海耶斯的买入信号（金/币涨而纳指跌时小仓买币，背离越强下注越大）'
                              % (who, metrics.get('div_asof') or '—',
                                 '%+.1f%%' % g20 if g20 is not None else '—',
                                 '%+.1f%%' % b20 if b20 is not None else '—',
                                 '%+.1f%%' % n20),
                      'value': best - n20})
    fd = metrics.get('fomc_days')
    if fd is not None and 0 <= fd <= 3:
        rules.append({'id': 'FOMC_WATCH', 'level': 'info',
                      'text': '12 月 FOMC 决议 %d 天内（北京 12/10 03:00）：'
                              '市场定价 +25bp 加息。海耶斯剧本：先加息 → 股市逼宫 → 明年 RMP'
                              % fd, 'value': fd})

    # 连续挤压：最近 N 个交易日都 ≥ 阈值
    persist = int(cfg['stress_persist_days'])
    recent = [d for d in days if daily[d].get('srf') is not None][-persist:]
    if len(recent) == persist and all(daily[d]['srf'] >= cfg['srf_stress_abs'] for d in recent):
        rules.append({'id': 'STRESS_PERSIST', 'level': 'warn',
                      'text': 'SRF 连续 %d 个交易日 ≥ %.0f 亿' % (persist, cfg['srf_stress_abs'] / 1e8),
                      'value': persist})

    if rmp_started or rmp_announced:
        light = 'red'
        g20 = metrics.get('div_gold20', metrics.get('gold_ret20'))
        b20 = metrics.get('div_btc20', metrics.get('btc_ret20'))
        if g20 is not None and b20 is not None:
            lead = ('黄金 20 日 %+.1f%% vs BTC %+.1f%%：%s'
                    % (g20, b20,
                       '金领先，符合「金先动」' if g20 > b20
                       else '金没领先 → 剧本这一步还没验证'))
            rules.append({'id': 'LEAD_CONFIRM', 'level': 'info', 'text': lead,
                          'value': metrics['gold_ret20']})
    elif any(r['level'] == 'warn' for r in rules):
        light = 'yellow'
    else:
        light = 'green'
    # SRF 抓不到或太旧时，不能给绿灯（没有证据 ≠ 没有压力）；但利差已经报警的黄灯要保留
    if light == 'green' and (srf is None or srf_stale):
        light = 'grey'

    return {'light': light, 'rules': rules, 'metrics': metrics, 'data_date': today}


def value_at_weekly(weekly, wkeys, field):
    for d in reversed(wkeys):
        if weekly[d].get(field) is not None:
            return weekly[d][field], d
    return None, None


def light_text(light):
    return {'green': '无压力', 'yellow': '挤压/逼宫中 · 等联储转向',
            'red': 'RMP 计划已公布（公告 > 0 或短债周增过线）', 'grey': '数据不足'}.get(light, light or '—')


# ---------------------------------------------------------------- 通知

def page_url():
    """通知点击要打开的链接。XNotify 只认带 scheme 的 URL：
    裸文件路径 /Users/... 点开是没反应的（2026-12-07 用户反馈的 bug），必须加 file://。"""
    if '://' in PAGE:
        return PAGE
    return 'file://' + PAGE


def notify_cloud(title, body):
    """云端通知：Bark 推手机 或 通用 webhook。成功返回 True。"""
    try:
        if BARK_KEY:
            payload = json.dumps({'device_key': BARK_KEY, 'title': title,
                                  'body': body[:1500], 'url': page_url()}).encode()
            req = urllib.request.Request('https://api.day.app/push', data=payload,
                                         headers={'Content-Type': 'application/json'})
            urllib.request.urlopen(req, timeout=15)
            return True
        if WEBHOOK:
            payload = json.dumps({'title': title, 'body': body[:1500],
                                  'url': page_url()}).encode()
            req = urllib.request.Request(WEBHOOK, data=payload,
                                         headers={'Content-Type': 'application/json'})
            urllib.request.urlopen(req, timeout=15)
            return True
    except Exception:
        pass
    return False


def notify(title, body):
    if os.environ.get('LIQ_NO_NOTIFY') == '1':
        return
    if notify_cloud(title, body):
        return
    def esc(s):
        return s.replace('\\', '\\\\').replace('"', '\\"')
    try:
        if os.path.isdir(XNOTIFY):
            r = subprocess.run(['/usr/bin/open', '-n', '-a', XNOTIFY, '--args',
                                page_url(), body[:1500], title], check=False, timeout=15)
            if r.returncode == 0:
                return
    except Exception:
        pass
    try:
        subprocess.run(['/usr/bin/osascript', '-e',
                        'display notification "%s" with title "%s" sound name "Glass"'
                        % (esc(body[:400]), esc(title))], check=False, timeout=10)
    except Exception:
        pass


def _bj_date(iso):
    """把 UTC ISO 时间转成北京日期（页面上「12-14 05:48」的 12-14 就应该是 fired 的日期）"""
    if not iso:
        return ''
    try:
        return datetime.fromisoformat(iso).astimezone(TZ).strftime('%Y-%m-%d')
    except Exception:
        return iso[:10]


def should_notify(state, result):
    """状态灯变化，或出现上一轮没有的规则，或海耶斯出了新的买入信号。返回 (要不要发, 原因, 新规则列表)。"""
    prev_light = state.get('light')
    active = set(state.get('active_rules') or [])
    new = [r for r in result['rules'] if r['id'] not in active]
    # 海耶斯的新信号：规则 id 一直是 HAYES_BUY（所以 active 里已有），要用 iso 指纹识别「新的那一条」
    hs = (result.get('metrics') or {}).get('hayes_signal') or {}
    hs_key = hs.get('iso') or ''
    if hs_key and hs_key != (state.get('hayes_sig') or '') and not new:
        hr = [r for r in result['rules'] if r['id'] == 'HAYES_BUY']
        if hr:
            return True, '海耶斯新买入信号：' + hr[0]['text'], hr
    if prev_light is None:
        return True, '首次运行 · 当前：%s' % light_text(result['light']), new
    if result['light'] != prev_light:
        return True, '状态：%s → %s' % (light_text(prev_light), light_text(result['light'])), new
    if new:
        return True, '新触发：' + '；'.join(r['text'] for r in new[:3]), new
    return False, '', []


def body_of(result, extra=None):
    m = result['metrics']
    parts = []
    if m.get('srf_max') is not None:
        parts.append('SRF 近%d日峰值 %.0f 亿（最新 %s%s）'
                     % (m.get('srf_window') or 5, m['srf_max'] / 1e8,
                        fmt_yi(m.get('srf')),
                        '，仅上午场' if m.get('srf_partial') else ''))
    if m.get('spread_bp') is not None:
        parts.append('SOFR−IORB %+.1fbp' % m['spread_bp'])
    if m.get('bills_wow') is not None:
        parts.append('bills 周增 %s' % fmt_syi(m['bills_wow']))
    if m.get('reserves') is not None:
        parts.append('准备金 %.2f 万亿' % (m['reserves'] / 1e12))
    lines = ['｜'.join(parts)]
    for r in result['rules'][:3]:
        lines.append('· ' + r['text'])
    sig = [r for r in result.get('rules') or [] if r['level'] == 'signal']
    if sig:
        lines.append('· ' + sig[0]['text'])
    if extra:
        lines.append(extra)
    return '\n'.join(lines)


# ---------------------------------------------------------------- 主流程

def stale_alert(state, result, today, min_days=3):
    """SRF 连续 min_days 天没更新 → 告警；同一天只告警一次。

    周末不跑 SRF：周一早上拿周五的数据来算「3 天没更新」是误报（2026-12-21 踩到）。
    所以除了自然日，还要数一遍工作日——不满 2 个工作日就先不喊。
    """
    age = (result.get('metrics') or {}).get('srf_age')
    if age is None or age < min_days or state.get('last_stale_alert') == today:
        return False, ''
    try:
        latest = (result.get('metrics') or {}).get('srf_latest')
        if latest:
            d0 = datetime.strptime(latest, '%Y-%m-%d').date()
            d1 = datetime.strptime(today, '%Y-%m-%d').date()
            biz = sum(1 for i in range(1, (d1 - d0).days + 1)
                      if (d0 + timedelta(days=i)).weekday() < 5)
            if biz < 2:
                return False, ''
    except Exception:
        pass
    return True, ('最新 SRF 数据是 %s，已 %d 天没更新。请查 liq.log 与网络。'
                  % ((result['metrics'].get('srf_latest') or '—'), age))


def print_calibration(series, cfg):
    """把阈值从「拍脑袋」换成历史分位：打印各指标分布，给出建议值"""
    daily = series.get('daily') or {}
    days = sorted(d for d in daily if daily[d].get('srf') is not None)
    srf = [daily[d]['srf'] for d in days]
    spreads = []
    for d in days:
        v = daily[d]
        if v.get('sofr') is not None and v.get('iorb') is not None:
            spreads.append(round((v['sofr'] - v['iorb']) * 100, 1))
    weekly = series.get('weekly') or {}
    wk = sorted(d for d in weekly if weekly[d].get('bills') is not None)
    wow = []
    for i in range(1, len(wk)):
        a, b = weekly[wk[i - 1]].get('bills'), weekly[wk[i]].get('bills')
        if a is not None and b is not None:
            wow.append((b - a) / 1e8)

    def show(name, vals, cur):
        if not vals:
            print('%-10s 无数据' % name)
            return
        q = {p: percentile(vals, p / 100.0) for p in (50, 75, 90, 95, 99)}
        print('%-10s n=%-4d 中位 %8.1f  90分位 %8.1f  95分位 %8.1f  99分位 %8.1f  | 当前 %s'
              % (name, len(vals), q[50], q[90], q[95], q[99], cur))

    print('历史分位（SRF 单位：亿，利差：bp，短债周增：亿）')
    show('SRF', [v / 1e8 for v in srf], '%.0f' % ((srf[-1] if srf else 0) / 1e8))
    show('SOFR-IORB', spreads, '%.1f' % (spreads[-1] if spreads else 0))
    show('bills周增', wow, '%.0f' % (wow[-1] if wow else 0))
    def rank(vals, cur):
        if not vals:
            return '—'
        return '%.0f%%' % (100.0 * sum(1 for v in vals if v <= cur) / len(vals))

    print('\n当前阈值在历史里的位置：SRF %s 亿 → %s 分位；利差 %.0fbp → %s 分位；'
          '短债周增 %.0f 亿 → %s 分位'
          % ('%.0f' % (cfg['srf_stress_abs'] / 1e8), rank([v / 1e8 for v in srf],
                                                          cfg['srf_stress_abs'] / 1e8),
             cfg['spread_stress_bp'], rank(spreads, cfg['spread_stress_bp']),
             cfg['bills_purchase_wow'] / 1e8, rank(wow, cfg['bills_purchase_wow'] / 1e8)))
    print('\n建议（按 95 分位，取整；样本越短越不可靠）：')
    if srf:
        print('  "srf_stress_abs": %d' % (round(percentile([v / 1e8 for v in srf], 0.95) / 10) * 10 * 1e8))
    if spreads:
        print('  "spread_stress_bp": %.1f' % (round(percentile(spreads, 0.95) * 2) / 2))
    if wow:
        print('  "bills_purchase_wow": %d' % (round(percentile(wow, 0.95) / 10) * 10 * 1e8))


def acquire_lock():
    f = open(LOCK, 'w')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def span_days(series, backfill=False):
    """回补窗口：睡了几周/几个月再开机，要按缺口补，不能永远只补 45 天"""
    today = datetime.now(TZ).date()
    daily = series.get('daily') or {}
    if backfill or not daily:
        return 400
    try:
        gap = (today - parse_date(max(daily))).days
    except Exception:
        return 400
    if gap > 45:
        return min(gap + 10, 900)     # 上限 900 天，避免一次拉太狠
    return 45


_FRED_BLOCK = {'until': 0.0}


def _fred_block_state():
    return _FRED_BLOCK


def collect(series, cfg, backfill=False):
    """并行拉数据并合并；每个源独立失败，互不影响。"""
    from concurrent.futures import ThreadPoolExecutor

    today = datetime.now(TZ).date()
    span = span_days(series, backfill)
    start = (today - timedelta(days=span)).isoformat()
    end = today.isoformat()
    since = (today - timedelta(days=500)).isoformat()

    db = _fred_block_state()

    def fb(sid, fn):
        """先试 FRED；403（或任何异常）就走官方备胎。

        一旦收到 403，本轮剩下的 FRED 调用就不再试了（省得反复撞 Akamai），
        一小时后下一轮再探。"""
        if time.time() < db.get('until', 0):
            return fn()
        try:
            return fetch_fred(sid, since)
        except Exception as e:
            if '403' in str(e):
                db['until'] = time.time() + 3600
            return fn()

    tasks = [
        ('srf', lambda: fetch_srf(start, end)),
        ('sofr', lambda: fetch_rates('secured', 'sofr', 300)),
        ('effr', lambda: fetch_rates('unsecured', 'effr', 300)),
        ('obfr', lambda: fetch_rates('unsecured', 'obfr', 300)),
        ('iorb', lambda: fetch_fred('IORB', since)),
        ('rrp', lambda: fb('RRPONTSYD', fetch_nyfed_rrp)),
        ('reserves', lambda: fb('WRESBAL', lambda: _h41_series('reserves'))),
        ('tga', lambda: fb('WTREGEN', lambda: _h41_series('tga'))),
        ('soma', fetch_soma),
        ('btc', fetch_btc),
        ('gold', fetch_gold_chain),
        ('real10', lambda: fb('DFII10', fetch_real10_treasury)),
        ('dxy', lambda: fetch_fred('DTWEXBGS', since)),
        ('ndx', lambda: fb('NASDAQ100', fetch_ndx_yahoo)),
        ('kre', fetch_kre),
        ('walcl', lambda: fb('WALCL', lambda: _h41_series('walcl'))),
        ('sep', fetch_sep),
        ('statement', fetch_statement),
        ('news', fetch_news),
        ('zec', fetch_zec),
        ('tsy', fetch_tsy_purchases),
        ('hayes', fetch_hayes_activity),
        ('hayes_pos', fetch_hayes_positions),
        ('stallions', fetch_stallions),
        ('rde', fetch_rde),
        ('nfci', fetch_nfci),
        ('bank_assets', lambda: fetch_fred('TLAACBW027SBOG', since)),
        ('hkma_usd', fetch_hkma_usd_deposits),
        ('rmp_sched', fetch_rmp_schedule),
    ]

    results = {}
    err = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(fn): name for name, fn in tasks}
        for fut in futs:
            name = futs[fut]
            try:
                results[name] = fut.result()
            except Exception as e:
                err.append('%s: %s' % (name, e))

    failed = set(x.split(':')[0] for x in err)
    ok = [n for n, _ in tasks if n not in failed]
    gold = results.get('gold') or {}

    merge_series(series, results.get('srf') or {}, results.get('sofr') or {},
                 results.get('effr') or {}, results.get('obfr') or {},
                 results.get('iorb') or {}, results.get('rrp') or {},
                 results.get('reserves') or {}, results.get('tga') or {},
                 results.get('soma') or {})
    merge_prices(series, results.get('btc') or {}, gold,
                 results.get('real10'), results.get('dxy'), results.get('ndx'))
    if results.get('kre'):
        prices = series.setdefault('prices', {})
        for day, v in results['kre'].items():
            prices.setdefault(day, {})['kre'] = v
    if results.get('zec'):
        prices = series.setdefault('prices', {})
        for day, v in results['zec'].items():
            prices.setdefault(day, {})['zec'] = v
    # 点阵图 / 决议 / 新闻：抓到就用新的，失败保留上次
    hv = results.get('hayes') or {}
    if hv.get('items'):
        series['hayes'] = hv['items']
        series['hayes_updated'] = hv.get('updated') or ''
    if results.get('walcl'):
        # 合并（不能覆盖）：FRED 403 时备胎只回最新一周，覆盖会把 4 周/13 周变化的历史抹掉
        fa = series.setdefault('fed_assets', {})
        for d, v in results['walcl'].items():
            fa[d] = float(v) * 1e6
    if results.get('nfci'):
        series['nfci'] = results['nfci']
    if results.get('bank_assets'):
        _ba = series.setdefault('bank_assets', {})
        for d, v in results['bank_assets'].items():
            _ba[d] = float(v)
    if results.get('hkma_usd'):
        series['hkma_usd'] = results['hkma_usd']
    if results.get('stallions'):
        series['stallions'] = results['stallions']
    for k in ('sep', 'statement', 'news', 'tsy', 'rmp_sched', 'hayes_pos', 'rde'):
        v = results.get(k)
        if v:
            series[k] = v
    dots = load_json(DOTS_FILE, None)
    if dots:
        series['dots'] = dots
    prune(series)
    return ok, err


def main(argv):
    dry = '--dry' in argv
    render_only = '--render' in argv
    backfill = '--backfill' in argv
    calibrate = '--calibrate' in argv
    offline = '--offline' in argv

    t0 = time.time()
    cfg = load_config()
    for d in (DIR,):
        for fn in os.listdir(d) if os.path.isdir(d) else []:
            if '.tmp' in fn:
                try:
                    os.remove(os.path.join(d, fn))
                except OSError:
                    pass

    series = load_json(SERIES, empty_series())
    state = load_json(STATE, {})
    if not isinstance(series, dict):
        series = empty_series()
    if not isinstance(state, dict):
        state = {}

    # 单轮最多跑 10 分钟：卡死的进程不会永远占着锁、挡住后面每一轮
    signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(600)

    lock = None
    if not dry:
        lock = acquire_lock()
        if lock is None:
            print('另一个实例在跑，跳过')
            return 0

    try:
        if calibrate:
            print_calibration(series, cfg)
            signal.alarm(0)
            return 0

        if render_only:
            result = evaluate(series, cfg)
            from liqpage import render
            write_text_atomic(PAGE, render(series, state, cfg, result))
            print('已重画：%s' % PAGE)
            signal.alarm(0)
            return 0

        if offline:
            online = False
            ok, err = [], ['offline: --offline 手动跳过联网']
        else:
            online = network_ok()
            if online:
                ok, err = collect(series, cfg, backfill)
            else:
                ok, err = [], ['offline: 网络预检失败，本轮用缓存']
        result = evaluate(series, cfg)
        result['metrics']['offline'] = not online
        result['metrics']['sources_ok'] = ok
        result['metrics']['errors'] = err
        note, reason, new_rules = should_notify(state, result)

        streak = int(state.get('fail_streak') or 0)
        streak = streak + 1 if err else 0
        if not note and streak and streak % 3 == 0:
            note, reason = True, '连续 %d 轮数据源异常' % streak

        print('数据源 OK: %s' % (','.join(ok) or '无'))
        if not online:
            print('离线：本轮未联网，页面用缓存数据（健康区会标注）')
        if err:
            print('失败: %s' % '; '.join(err))
        print('灯: %s  %s' % (result['light'], light_text(result['light'])))
        print('通知: %s%s' % ('是' if note else '否', ('（%s）' % reason) if note else ''))
        print(body_of(result))

        if dry:
            print('[dry] 不写文件')
            return 0

        today8 = datetime.now(TZ).strftime('%Y-%m-%d')
        stale, stale_msg = stale_alert(state, result, today8)
        if stale:
            notify('美元流动性：SRF 数据中断', stale_msg)
            state['last_stale_alert'] = today8

        if note and cfg['notify']:
            notify('美元流动性 %s：%s' % (result['data_date'] or '—', light_text(result['light'])),
                   body_of(result, reason))

        state['light'] = result['light']
        state['data_date'] = result['data_date']
        state['last_run'] = datetime.now(TZ).strftime('%Y-%m-%d %H:%M:%S')
        state['active_rules'] = [r['id'] for r in result['rules']]
        state['hayes_sig'] = ((result.get('metrics') or {}).get('hayes_signal') or {}).get('iso') or ''
        state['fail_streak'] = streak
        state['last_err'] = '; '.join(err)[:400]
        fired = state.get('fired') or {}
        stamp = datetime.now(TZ).strftime('%Y-%m-%d %H:%M')
        mm = result['metrics']
        date_of = {'SRF_STRESS': mm.get('srf_max_date'),
                   'SPREAD_STRESS': mm.get('spread_date'),
                   'FOMC_WATCH': datetime.now(TZ).strftime('%Y-%m-%d'),
                   # 他本人动作按推文日期记，不按 SRF 数据日（否则会显示早几天的日期）
                   'HAYES_BUY': _bj_date((mm.get('hayes_signal') or {}).get('iso'))}
        for r in new_rules:
            fired['%s:%s' % (date_of.get(r['id']) or result['data_date'], r['id'])] = stamp
        cut = (datetime.now(TZ).date() - timedelta(days=90)).isoformat()
        state['fired'] = {k: v for k, v in fired.items() if k.split(':')[0] >= cut}

        write_json_atomic(SERIES, series)
        write_json_atomic(STATE, state)

        from liqpage import render
        write_text_atomic(PAGE, render(series, state, cfg, result))

        # B 方案：本机生成完直接发布到 GitHub Pages（gh-pages 分支）。
        # 失败只影响"线上页面更新时间"，不影响本地监控，所以静默兜底。
        pub = os.path.join(DIR, 'publish_pages.sh')
        # 数据残缺时别发布：本机 FRED 403 的那版会顶掉云端 CI 用干净 IP 抓到的页面
        if (os.path.exists(pub) and os.environ.get('LIQ_NO_PUBLISH') != '1'
                and len(err) <= 3):
            try:
                subprocess.run(['/bin/bash', pub], check=False, timeout=150,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass

        log('light=%s data=%s srf=%.1fB spread=%s bills_wow=%s warn=%d err=%d dur=%.0fs' % (
            result['light'], result['data_date'],
            (result['metrics'].get('srf') or 0) / 1e9,
            result['metrics'].get('spread_bp'), result['metrics'].get('bills_wow'),
            len(result['rules']), len(err), time.time() - t0))
        with open(HEARTBEAT, 'w') as f:
            f.write(str(int(time.time())))
    finally:
        signal.alarm(0)
        if lock:
            lock.close()

    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
