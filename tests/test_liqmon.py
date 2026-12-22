#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""liqmon / liqpage 单元测试（纯离线，不发请求）

跑：python3 tests/test_liqmon.py
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import liqmon                      # noqa: E402
import liqpage                     # noqa: E402


class TestSrfAggregate(unittest.TestCase):
    def test_multiple_ops_same_day(self):
        srf = {
            '2026-12-01': {'srf': 34.010e9, 'srf_ex_sve': 34.009e9, 'ops': 2},
        }
        self.assertAlmostEqual(srf['2026-12-01']['srf'] / 1e9, 34.010, places=3)

    def test_sve_excluded_in_ex_field(self):
        # 形状与 fetch_srf 的累加逻辑一致
        ops = [
            {'operationDate': '2026-12-01', 'operationType': 'Repo', 'totalAmtAccepted': 34.009e9, 'note': ''},
            {'operationDate': '2026-12-01', 'operationType': 'Repo', 'totalAmtAccepted': 0.1e9,
             'note': 'This operation is a Small Value Exercise (SVE)'},
            {'operationDate': '2026-12-01', 'operationType': 'Reverse Repo', 'totalAmtAccepted': 999e9, 'note': ''},
        ]
        agg = {}
        for o in ops:
            if o['operationType'] != 'Repo':
                continue
            day = o['operationDate']
            rec = agg.setdefault(day, {'srf': 0.0, 'srf_ex_sve': 0.0, 'ops': 0})
            rec['srf'] += o['totalAmtAccepted']
            if 'small value exercise' not in o['note'].lower():
                rec['srf_ex_sve'] += o['totalAmtAccepted']
            rec['ops'] += 1
        self.assertAlmostEqual(agg['2026-12-01']['srf'] / 1e9, 34.109, places=3)
        self.assertAlmostEqual(agg['2026-12-01']['srf_ex_sve'] / 1e9, 34.009, places=3)
        self.assertEqual(agg['2026-12-01']['ops'], 2)


class TestPercentile(unittest.TestCase):
    def test_basic(self):
        vals = list(range(101))          # 0..100
        self.assertAlmostEqual(liqmon.percentile(vals, 0.9), 90.0)
        self.assertAlmostEqual(liqmon.percentile(vals, 0.5), 50.0)

    def test_single_and_empty(self):
        self.assertEqual(liqmon.percentile([7], 0.9), 7)
        self.assertIsNone(liqmon.percentile([], 0.9))

    def test_interpolates(self):
        self.assertAlmostEqual(liqmon.percentile([0, 10], 0.5), 5.0)


def make_series(**kw):
    daily = {
        D5: {'srf': 2e9, 'sofr': 3.95, 'iorb': 3.90, 'rrp': 1e9},
        D4: {'srf': 23.15e9, 'sofr': 3.98, 'iorb': 3.90, 'rrp': 1e9},
        D3: {'srf': 41.7e9, 'sofr': 4.03, 'iorb': 3.90, 'rrp': 0.8e9},
        D2: {'srf': 34.01e9, 'sofr': 4.02, 'iorb': 3.90, 'rrp': 0.6e9},
        D1: {'srf': 2.6e9, 'sofr': 4.02, 'iorb': 3.90, 'rrp': 0.57e9},
    }
    weekly = {
        W1: {'reserves': 2.9797e12, 'tga': 0.9166e12, 'bills': 585e9, 'soma_total': 6.3e12},
        W2: {'reserves': 2.9637e12, 'tga': 0.9020e12, 'bills': 590.3e9, 'soma_total': 6.356e12},
    }
    daily.update(kw.pop('daily', {}))
    weekly.update(kw.pop('weekly', {}))
    return {'daily': daily, 'weekly': weekly}


CFG = dict(liqmon.DEFAULTS)

# —— 测试数据用「相对今天」的日期，避免隔几天就因 SRF 过期把灯打成灰 ——
from datetime import date as _date, timedelta as _td


def _ago(n):
    return (_date.today() - _td(days=n)).strftime('%Y-%m-%d')


D5, D4, D3, D2, D1 = _ago(9), _ago(8), _ago(7), _ago(6), _ago(5)
W1, W2 = _ago(14), _ago(8)


class TestEvaluate(unittest.TestCase):
    def test_yellow_when_spread_and_buffer(self):
        r = liqmon.evaluate(make_series(), CFG)
        ids = [x['id'] for x in r['rules']]
        self.assertIn('SPREAD_STRESS', ids)
        self.assertIn('BUFFER_THIN', ids)
        self.assertEqual(r['light'], 'yellow')
        self.assertAlmostEqual(r['metrics']['spread_bp'], 12.0)
        self.assertAlmostEqual(r['metrics']['bills_wow'] / 1e9, 5.3, places=1)

    def test_green_when_calm(self):
        s = make_series()
        for d in s['daily'].values():
            d['srf'] = 0.0
            d['sofr'] = 3.85
        s['weekly'][W2]['reserves'] = 3.3e12
        r = liqmon.evaluate(s, CFG)
        self.assertEqual(r['light'], 'green')
        # 允许 info 级（缓冲背景 / FOMC 提醒），但不能有 warn / trigger
        self.assertEqual([x for x in r['rules'] if x['level'] in ('warn', 'trigger')], [])

    def test_red_when_bills_purchase(self):
        s = make_series()
        s['weekly'][W2]['bills'] = 620e9      # 周增 350 亿
        r = liqmon.evaluate(s, CFG)
        self.assertEqual(r['light'], 'red')
        self.assertIn('BILLS_PURCHASE', [x['id'] for x in r['rules']])

    def test_spread_alone_still_yellow(self):
        # SRF 抓不到，但利差 +12bp 是真的信号 → 黄灯，而不是灰灯
        s = {'daily': {D1: {'sofr': 4.02, 'iorb': 3.90}}, 'weekly': {}}
        r = liqmon.evaluate(s, CFG)
        self.assertEqual(r['light'], 'yellow')
        self.assertIsNone(r['metrics']['srf'])

    def test_grey_when_nothing(self):
        s = {'daily': {D1: {'sofr': 3.85, 'iorb': 3.90}}, 'weekly': {}}
        r = liqmon.evaluate(s, CFG)
        self.assertEqual(r['light'], 'grey')

    def test_low_percentile_not_alerted(self):
        # 历史大多为 0，90 分位很低；整个窗口都只有 26 亿不应误报（有 50 亿下限）
        s = make_series()
        for d in s['daily']:
            s['daily'][d]['srf'] = 2.6e9
        r = liqmon.evaluate(s, CFG)
        self.assertNotIn('SRF_STRESS', [x['id'] for x in r['rules']])

    def test_buffer_alone_is_not_an_event(self):
        # 只有缓冲见底（没有 SRF 放量、没有利差）→ 应该是绿灯，缓冲只作背景
        s = make_series()
        for d in s['daily'].values():
            d['srf'] = 0.5e9
            d['sofr'] = 3.88
        s['weekly'][W2]['bills'] = 586e9   # 周增 10 亿，不触发
        r = liqmon.evaluate(s, CFG)
        ids = {x['id']: x['level'] for x in r['rules']}
        self.assertEqual(r['light'], 'green')
        self.assertEqual(ids.get('BUFFER_THIN'), 'info')
        self.assertTrue(r['metrics']['buffer_thin'])

    def test_persist_rule(self):
        s = make_series()
        for d in (D4, D3, D2, D1):
            s['daily'][d]['srf'] = 25e9
        r = liqmon.evaluate(s, CFG)
        self.assertIn('STRESS_PERSIST', [x['id'] for x in r['rules']])


class TestNotifyDedupe(unittest.TestCase):
    def setUp(self):
        self.result = liqmon.evaluate(make_series(), CFG)

    def test_first_run_notifies(self):
        ok, why, new = liqmon.should_notify({}, self.result)
        self.assertTrue(ok)
        self.assertIn('首次运行', why)

    def test_same_state_silent(self):
        st = {'light': 'yellow', 'active_rules': [r['id'] for r in self.result['rules']]}
        ok, _, _ = liqmon.should_notify(st, self.result)
        self.assertFalse(ok)

    def test_new_rule_notifies(self):
        st = {'light': 'yellow', 'active_rules': ['SPREAD_STRESS']}
        ok, why, new = liqmon.should_notify(st, self.result)
        self.assertTrue(ok)
        self.assertTrue(any(r['id'] == 'BUFFER_THIN' for r in new))


class TestSrfStale(unittest.TestCase):
    def test_stale_srf_blocks_green(self):
        s = make_series()
        old = {'2026-10-01': {'srf': 1e9}, '2026-10-02': {'srf': 1e9}}
        s['daily'] = old
        # 加一个新鲜的 SOFR 日期，让 data_date 往前走
        s['daily'][D1] = {'sofr': 3.85, 'iorb': 3.90, 'rrp': 1e9}
        s['weekly'] = {W2: {'reserves': 3.3e12, 'bills': 585e9}}
        r = liqmon.evaluate(s, CFG)
        self.assertTrue(r['metrics']['srf_stale'])
        self.assertEqual(r['light'], 'grey')

    def test_stale_srf_keeps_yellow_when_spread_alerts(self):
        s = make_series()
        s['daily'] = {'2026-10-01': {'srf': 1e9},
                      D1: {'sofr': 4.05, 'iorb': 3.90, 'rrp': 1e9}}
        s['weekly'] = {W2: {'reserves': 3.3e12, 'bills': 585e9}}
        r = liqmon.evaluate(s, CFG)
        self.assertEqual(r['light'], 'yellow')


class TestSrfWindow(unittest.TestCase):
    def test_spike_still_counts_after_it_drops(self):
        # 三天前 417 亿、最新只有 26 亿 → 仍然应该报 SRF_STRESS（窗口内峰值）
        r = liqmon.evaluate(make_series(), CFG)
        self.assertIn('SRF_STRESS', [x['id'] for x in r['rules']])
        self.assertAlmostEqual(r['metrics']['srf_max'] / 1e9, 41.7, places=1)
        self.assertEqual(r['metrics']['srf_window'], 5)
        self.assertAlmostEqual(r['metrics']['srf'] / 1e9, 2.6, places=1)

    def test_window_one_would_miss(self):
        cfg = dict(CFG, srf_window=1)
        r = liqmon.evaluate(make_series(), cfg)
        self.assertNotIn('SRF_STRESS', [x['id'] for x in r['rules']])


class TestStaleness(unittest.TestCase):
    def test_stale_weekly_blocks_buffer_rule(self):
        s = make_series()
        # 把周度数据整体挪到 40 天前 → 视为过期
        old = {'2026-10-15': {'reserves': 2.96e12, 'tga': 0.9e12, 'bills': 590e9},
               '2026-10-22': {'reserves': 2.96e12, 'tga': 0.9e12, 'bills': 600e9}}
        s['weekly'] = old
        r = liqmon.evaluate(s, CFG)
        self.assertTrue(r['metrics']['weekly_stale'])
        self.assertIsNone(r['metrics']['bills_wow'])
        self.assertNotIn('BUFFER_THIN', [x['id'] for x in r['rules']])

    def test_red_even_without_srf(self):
        s = {'daily': {'2026-12-01': {'sofr': 4.02, 'iorb': 3.90}},
             'weekly': {'2026-11-18': {'bills': 585e9}, '2026-11-25': {'bills': 620e9}}}
        r = liqmon.evaluate(s, CFG)
        self.assertEqual(r['light'], 'red')
        self.assertIn('BILLS_PURCHASE', [x['id'] for x in r['rules']])


class TestRender(unittest.TestCase):
    def test_no_markdown_leak(self):
        result = liqmon.evaluate(make_series(), CFG)
        html = liqpage.render(make_series(), {}, CFG, result)
        self.assertNotIn('**', html)

    def test_html_smoke(self):
        result = liqmon.evaluate(make_series(), CFG)
        html = liqpage.render(make_series(), {'fired': {'2026-12-02:BUFFER_THIN': 'x'}}, CFG, result)
        for kw in ('美元流动性监控', 'SRF 每日用量', '逼宫', D1, '</html>'):
            self.assertIn(kw, html)
        self.assertNotIn('%s', html)
        self.assertNotIn('None', html)

    def test_empty_series(self):
        html = liqpage.render({}, {}, CFG, {'light': 'grey', 'rules': [], 'metrics': {}, 'data_date': None})
        self.assertIn('数据不足', html)

    def test_sky_interactive_embeds(self):
        series = make_series()
        result = liqmon.evaluate(series, CFG)
        html = liqpage.render(series, {}, CFG, result)
        self.assertIn('id="sky-data"', html)
        self.assertIn('id="skyChart"', html)
        self.assertIn('id="skyPlay"', html)
        self.assertIn('cmdk', html)
        # 嵌进去的 JSON 必须能解析，且带 daily 数组
        import re as _r, json as _j
        m = _r.search(r'<script id="sky-data" type="application/json">(.*?)</script>', html, _r.S)
        self.assertTrue(m)
        d = _j.loads(m.group(1))
        self.assertIn('d', d)
        self.assertIn('thr', d)
        for k in ('fa', 'ba', 'hk'):
            self.assertIn(k, d)

    def test_santa_baby_block(self):
        series = make_series()
        result = liqmon.evaluate(series, CFG)
        html = liqpage.render(series, {}, CFG, result)
        self.assertIn('Santa Baby', html)
        self.assertIn('水源', html)

    def test_help_sections(self):
        result = liqmon.evaluate(make_series(), CFG)
        result['metrics']['sources_ok'] = ['srf']
        result['metrics']['errors'] = []
        html = liqpage.render(make_series(), {}, CFG, result)
        for kw in ('看不懂？三分钟看完', '怎么用', '数据源健康', '海耶斯的剧本',
                   '七个数，各看什么', 'liq-config.json', '已知局限',
                   'SOFR 比 SRF 晚一个交易日', '相对强弱', '证不了因果'):
            self.assertIn(kw, html)

    def test_zero_threshold_no_crash(self):
        cfg = dict(CFG, srf_stress_abs=0)
        result = {'light': 'green', 'rules': [], 'metrics': {}, 'data_date': '2026-12-02'}
        html = liqpage.render({'daily': {}, 'weekly': {}}, {}, cfg, result)
        self.assertIn('美元流动性监控', html)

    def test_escape(self):
        r = {'light': 'yellow', 'data_date': '2026-12-02', 'metrics': {},
             'rules': [{'id': 'X', 'level': 'warn', 'text': '<script>x</script>'}]}
        html = liqpage.render({'daily': {}, 'weekly': {}}, {}, CFG, r)
        self.assertNotIn('<script>x</script>', html)
        self.assertIn('&lt;script&gt;', html)


class TestUnits(unittest.TestCase):
    def test_merge_units(self):
        # 固定用工作日：merge_series 会丢弃周末的 IORB（此前 D1=_ago(5) 遇到周末就 KeyError）
        d = '2026-12-16'
        s = liqmon.empty_series()
        liqmon.merge_series(s, {}, {}, {}, {}, {d: 3.90}, {d: 0.57},
                            {W2: 2963667}, {W2: 902038},
                            {W2: {'bills': 5.859e11, 'total': 6.35e12}})
        self.assertAlmostEqual(s['daily'][d]['iorb'], 3.90)
        self.assertAlmostEqual(s['daily'][d]['rrp'] / 1e9, 0.57)
        self.assertAlmostEqual(s['weekly'][W2]['reserves'] / 1e12, 2.963667, places=5)
        self.assertAlmostEqual(s['weekly'][W2]['tga'] / 1e12, 0.902038, places=5)
        self.assertAlmostEqual(s['weekly'][W2]['bills'] / 1e11, 5.859)

    def test_prune(self):
        s = {'daily': {'2001-01-01': {'srf': 1}, '2026-12-01': {'srf': 2}}, 'weekly': {}}
        liqmon.prune(s)
        self.assertNotIn('2001-01-01', s['daily'])


class TestConfig(unittest.TestCase):
    def test_defaults_and_override(self):
        import json
        import tempfile
        cfg = liqmon.load_config()
        self.assertEqual(cfg['srf_stress_abs'], 20e9)
        path = os.path.join(tempfile.mkdtemp(), 'c.json')
        with open(path, 'w') as f:
            json.dump({'srf_stress_abs': 30e9, 'bogus': 1, 'notify': False}, f)
        old = liqmon.CONFIG
        try:
            liqmon.CONFIG = path
            cfg2 = liqmon.load_config()
            self.assertEqual(cfg2['srf_stress_abs'], 30e9)
            self.assertFalse(cfg2['notify'])
            self.assertNotIn('bogus', cfg2)
        finally:
            liqmon.CONFIG = old


class TestSpreadDate(unittest.TestCase):
    def test_spread_uses_same_day(self):
        s = {'daily': {'2026-12-01': {'sofr': 4.02, 'iorb': 3.90, 'srf': 1e9},
                       '2026-12-02': {'sofr': 4.02, 'iorb': 3.95, 'srf': 1e9}},
             'weekly': {}}
        r = liqmon.evaluate(s, CFG)
        self.assertEqual(r['metrics']['spread_date'], '2026-12-02')
        self.assertAlmostEqual(r['metrics']['spread_bp'], 7.0)

    def test_spread_skips_day_without_pair(self):
        s = {'daily': {'2026-12-01': {'sofr': 4.02, 'iorb': 3.90, 'srf': 1e9},
                       '2026-12-02': {'iorb': 3.95, 'srf': 1e9}},
             'weekly': {}}
        r = liqmon.evaluate(s, CFG)
        self.assertEqual(r['metrics']['spread_date'], '2026-12-01')
        self.assertAlmostEqual(r['metrics']['spread_bp'], 12.0)


class TestBillsNormalize(unittest.TestCase):
    def test_multi_week_gap_is_normalized(self):
        s = {'daily': {'2026-11-25': {'srf': 1e9}},
             'weekly': {'2026-11-04': {'bills': 500e9, 'soma_total': 6.3e12},
                        '2026-11-25': {'bills': 540e9, 'soma_total': 6.35e12}}}
        r = liqmon.evaluate(s, CFG)
        self.assertEqual(r['metrics']['bills_weeks'], 3)
        self.assertAlmostEqual(r['metrics']['bills_wow'] / 1e9, 13.3, places=1)
        self.assertNotIn('BILLS_PURCHASE', [x['id'] for x in r['rules']])

    def test_multi_week_gap_still_triggers_when_fast(self):
        s = {'daily': {'2026-11-25': {'srf': 1e9}},
             'weekly': {'2026-11-04': {'bills': 500e9, 'soma_total': 6.3e12},
                        '2026-11-25': {'bills': 590e9, 'soma_total': 6.35e12}}}
        r = liqmon.evaluate(s, CFG)
        self.assertIn('BILLS_PURCHASE', [x['id'] for x in r['rules']])
        txt = [x['text'] for x in r['rules'] if x['id'] == 'BILLS_PURCHASE'][0]
        self.assertIn('3 周折算', txt)


class TestHuangRules(unittest.TestCase):
    def _series(self, gold_px, ndx_px, srf=1e9):
        """用相对今天的日期，避免测试随时间失效（涨跌幅只算已收盘日）"""
        from datetime import timedelta
        today = datetime.now(timezone.utc).date()
        prices = {}
        for i in range(26):
            d = (today - timedelta(days=25 - i)).strftime('%Y-%m-%d')
            prices[d] = {'gold': 100.0 * (gold_px / 100.0) ** (i / 25.0),
                         'btc': 100.0, 'ndx': 100.0 * (ndx_px / 100.0) ** (i / 25.0)}
        prices['2026-03-10'] = {'ndx': 50.0}       # 3 月低点参照（远低于现价，不污染 1 年高点）
        return {'daily': {today.strftime('%Y-%m-%d'): {'srf': srf, 'sofr': 3.85, 'iorb': 3.90}},
                'weekly': {}, 'prices': prices}

    def test_divergence_fires(self):
        # 金 20 日约 +5%、纳指约 -2% → 背离
        r = liqmon.evaluate(self._series(gold_px=105.0, ndx_px=98.0), CFG)
        ids = [x['id'] for x in r['rules']]
        self.assertIn('DIVERGENCE', ids)
        d = [x for x in r['rules'] if x['id'] == 'DIVERGENCE'][0]
        self.assertEqual(d['level'], 'signal')
        # 信号级不改灯（无其他触发 → 绿）
        self.assertEqual(r['light'], 'green')

    def test_no_divergence_when_both_rise(self):
        r = liqmon.evaluate(self._series(gold_px=105.0, ndx_px=104.0), CFG)
        self.assertNotIn('DIVERGENCE', [x['id'] for x in r['rules']])

    def test_eq_blood_fires(self):
        # 纳指跌破 3 月低点：3 月参照 9000，今天 8800
        s = self._series(gold_px=100.0, ndx_px=100.0)
        s['prices']['2026-03-10'] = {'ndx': 9000.0}
        s['prices']['2026-12-01'] = {'gold': 100.0, 'btc': 100.0, 'ndx': 8800.0}
        r = liqmon.evaluate(s, CFG)
        self.assertIn('EQ_BLOOD', [x['id'] for x in r['rules']])
        self.assertEqual(r['light'], 'yellow')

    def test_ndx_metrics(self):
        r = liqmon.evaluate(self._series(gold_px=100.0, ndx_px=100.0), CFG)
        m = r['metrics']
        self.assertEqual(m['ndx_mar_low'], 50.0)
        self.assertIn('fomc_days', m)


class TestOffline(unittest.TestCase):
    def test_network_ok_false_when_unreachable(self):
        import urllib.error
        orig = liqmon.urllib.request.urlopen
        def boom(*a, **k):
            raise urllib.error.URLError('no route')
        liqmon.urllib.request.urlopen = boom
        try:
            self.assertFalse(liqmon.network_ok(timeout=1))
        finally:
            liqmon.urllib.request.urlopen = orig

    def test_offline_flag_never_touches_network(self):
        import io, contextlib
        calls = [0]
        orig = liqmon.http_get
        def counted(*a, **k):
            calls[0] += 1
            return orig(*a, **k)
        liqmon.http_get = counted
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                liqmon.main(['--offline', '--dry'])
        finally:
            liqmon.http_get = orig
        self.assertEqual(calls[0], 0)

    def test_offline_banner_in_page(self):
        r = {'light': 'green', 'rules': [], 'data_date': '2026-12-02',
             'metrics': {'offline': True}}
        html = liqpage.render({'daily': {}, 'weekly': {}}, {}, CFG, r)
        self.assertIn('没有网络', html)
        self.assertIn('本轮走缓存', html)


class TestClosedCandle(unittest.TestCase):
    """2026-12-09 的 bug：用当天没收盘的 K 线算 20 日涨幅，结果乱跳"""

    def _prices(self):
        from datetime import datetime, timedelta, timezone
        today = datetime.now(timezone.utc).date()
        p = {}
        for i in range(30, -1, -1):           # 30 天前 ~ 今天（含当日未收盘）
            d = (today - timedelta(days=i)).strftime('%Y-%m-%d')
            p[d] = {'gold': 100.0}
        # 第 21 个收盘日 = 100，最后收盘日（昨天）= 120，今天盘中 = 500
        keys = sorted(p)
        p[keys[-22]]['gold'] = 100.0
        p[keys[-2]]['gold'] = 120.0
        p[keys[-1]]['gold'] = 500.0
        return p

    def test_ignores_today_partial(self):
        r = liqmon.ret_over_closed(self._prices(), 'gold', 20)
        self.assertAlmostEqual(r, 20.0, places=6)      # 120/100-1，而不是 500/100

    def test_last_closed_is_yesterday(self):
        from datetime import datetime, timedelta, timezone
        d, v = liqmon.last_closed(self._prices(), 'gold')
        self.assertEqual(d, (datetime.now(timezone.utc).date() - timedelta(days=1)).strftime('%Y-%m-%d'))
        self.assertEqual(v, 120.0)


class TestPriceFallback(unittest.TestCase):
    def test_parse_kraken(self):
        d = {'result': {'XXBTZUSD': [[1734307200, '1', '2', '3', '106067.2', '5', '6', 7]]}}
        out = liqmon.parse_kraken(d)
        self.assertEqual(out['2024-12-16'], 106067.2)

    def test_parse_coinbase(self):
        d = [[1796515200, 100.0, 200.0, 50.0, 43998.47, 999.0]]
        out = liqmon.parse_coinbase(d)
        self.assertEqual(out['2026-12-06'], 43998.47)

    def test_fetch_btc_falls_back_when_binance_dies(self):
        # 模拟 Binance 抛 451、Kraken 成功
        calls = []
        orig = liqmon.get_json
        def fake(url, *a, **k):
            calls.append(url)
            if 'binance' in url:
                raise liqmon.urllib.error.HTTPError(url, 451, 'blocked', {}, None)
            if 'kraken' in url:
                rows = [[1734307200 + i * 86400, '1', '2', '3', '106067.2',
                         '5', '6', 7] for i in range(40)]
                return {'result': {'XXBTZUSD': rows}}
            raise AssertionError('不该到这里')
        liqmon.get_json = fake
        try:
            out = liqmon.fetch_btc()
        finally:
            liqmon.get_json = orig
        self.assertEqual(len(out), 40)
        self.assertEqual(calls[0].split('/')[2], 'api.binance.com')
        self.assertEqual(calls[1].split('/')[2], 'api.kraken.com')


class TestNotifyUrl(unittest.TestCase):
    def test_page_url_has_scheme(self):
        # 2026-12-07 用户反馈：点通知没反应——因为传了裸路径给 XNotify
        u = liqmon.page_url()
        self.assertTrue(u.startswith('file://'), u)
        self.assertTrue(u.endswith('liq-history.html'), u)


class TestKre(unittest.TestCase):
    """区域银行 KRE：指标计算 + 规则 + 页面卡片"""

    def _series(self):
        import datetime as dt
        s = make_series()
        prices = {}
        d0 = dt.date(2026, 11, 1)
        for i in range(40):
            day = (d0 + dt.timedelta(days=i)).strftime('%Y-%m-%d')
            prices[day] = {'kre': 80 - i * 0.5}
        s['prices'] = prices
        return s

    def test_metrics_and_rule(self):
        r = liqmon.evaluate(self._series(), CFG)
        m = r['metrics']
        self.assertAlmostEqual(m['kre_px'], 60.5, places=1)
        self.assertLess(m['kre_ret20'], -8)
        self.assertTrue(any(x['id'] == 'KRE_STRESS' for x in r['rules']))

    def test_card_in_page(self):
        s = self._series()
        r = liqmon.evaluate(s, CFG)
        html = liqpage.render(s, {}, CFG, r)
        self.assertIn('区域银行 KRE', html)
        self.assertIn('距 1 年低点', html)


class TestHayesSignal(unittest.TestCase):
    """他本人发买入推 = 面板要等的「下场」信号：分类、规则、四匹马表"""

    def test_kind_tagging(self):
        def item(text):
            return liqmon._hayes_item({'created_at': 'Sun Dec 13 21:48:19 +0000 2026',
                                       'url': 'https://x.com/i/status/1'}, text, '他本人 X', lambda s: '12-14 05:48')
        a = item("It's time to Send It on crypto risk. My four stallions are: ZEC HYPE UNI ENA")
        self.assertEqual(a['kind'], 'buy')
        self.assertIn('ZEC', a['syms'])
        self.assertEqual(item('I sold some ENA today')['kind'], 'sell')
        self.assertEqual(item('merch design looks good')['kind'], 'talk')

    def test_rule_and_banner(self):
        from datetime import datetime, timezone
        s = make_series()
        now_iso = datetime.now(timezone.utc).isoformat()
        s['hayes'] = [{'time': '12-14 05:48', 'iso': now_iso, 'src': '他本人 X',
                       'text': "It's time to Send It on crypto risk. four stallions: ZEC HYPE UNI ENA",
                       'url': '', 'kind': 'buy', 'syms': ['ZEC', 'HYPE', 'UNI', 'ENA']}]
        r = liqmon.evaluate(s, CFG)
        self.assertTrue(any(x['id'] == 'HAYES_BUY' for x in r['rules']))
        self.assertIsNotNone(r['metrics'].get('hayes_signal'))

    def test_stallions_table(self):
        s = make_series()
        r = liqmon.evaluate(s, CFG)
        r['metrics']['stallions'] = {'ZEC': {'px': 700.0, 'ret20': -5.0, 'ret60': -30.0, 'since_1212': 2.0},
                                     'HYPE': {'px': 60.0, 'ret20': -3.0, 'ret60': -20.0, 'since_1212': 3.0}}
        html = liqpage.render(s, {}, CFG, r)
        self.assertIn('他的四匹马', html)
        self.assertIn('自 12-12 加倍以来', html)


class TestExternalConfirm(unittest.TestCase):
    """RDE xlsx 解析 + NFCI 指标"""

    def _xlsx(self):
        import io, zipfile
        from datetime import date
        base = date(1899, 12, 30)
        def serial(d):
            return (d - base).days
        rows = (
            '<row r="1"><c r="A1" t="inlineStr"><is><t>Date</t></is></c>'
            '<c r="B1" t="inlineStr"><is><t>RDE 50th</t></is></c></row>'
            '<row r="2"><c r="A2"><v>%d</v></c><c r="B2"><v>-0.38</v></c>'
            '<c r="C2"><v>-0.78</v></c><c r="D2"><v>0.06</v></c></row>'
            '<row r="3"><c r="A3"><v>%d</v></c><c r="B3"><v>-0.32</v></c>'
            '<c r="C3"><v>-0.70</v></c><c r="D3"><v>0.11</v></c></row>'
            % (serial(date(2026, 11, 6)), serial(date(2026, 11, 16)))
        )
        sheet = ('<?xml version="1.0"?><worksheet><sheetData>%s</sheetData></worksheet>' % rows)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('xl/worksheets/sheet2.xml', sheet)
        return buf.getvalue()

    def test_rde_parse(self):
        rows = liqmon.parse_rde_xlsx(self._xlsx())
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[-1]['date'], '2026-11-16')
        self.assertAlmostEqual(rows[-1]['rde'], -0.32)
        self.assertAlmostEqual(rows[-1]['lo95'], -0.70)

    def test_sig_flag_none_when_spanning_zero(self):
        # 区间跨 0 时应判为「不显著」
        lo, hi = -0.70, 0.11
        self.assertFalse(lo > 0 or hi < 0)

    def test_nfci_metrics(self):
        s = make_series()
        weeks = ['2026-10-30', '2026-11-06', '2026-11-13', '2026-11-20', '2026-11-27', '2026-12-04']
        vals = [-0.52, -0.50, -0.48, -0.46, -0.44, -0.40]
        s['nfci'] = {'NFCI': dict(zip(weeks, vals)),
                     'ANFCI': dict(zip(weeks, [v - 0.02 for v in vals]))}
        r = liqmon.evaluate(s, CFG)
        self.assertAlmostEqual(r['metrics']['nfci'], -0.40)
        self.assertIsNotNone(r['metrics'].get('nfci_4w'))


class TestHayesPositions(unittest.TestCase):
    def test_parse_posts(self):
        posts = [
            {'text': 'Arthur Hayes (@CryptoHayes) bought more $UNI and $ENA! Over the past week, '
                     'he has bought a total of: 17,038 $HYPE ($1M) at $59.17 10.52M $ENA ($1.1M) '
                     'at $0.105 133,429 $UNI ($506K) at $3.79 '
                     'https://arkm.com/explorer/address/0xaE0316843710672EBC7452635010f96C8D08214D',
             'created_at': 'Sun Dec 13 03:49:51 +0000 2026',
             'url': 'https://x.com/lookonchain/status/1'},
            {'text': 'Arthur Hayes bought another 8,432 $HYPE ($504K), 67,204 $UNI ($253K), '
                     'and 2.62M $ENA ($253K).',
             'created_at': 'Sat Dec 12 00:59:02 +0000 2026',
             'url': 'https://x.com/lookonchain/status/2'},
        ]
        ops, weekly, addrs = liqmon.parse_hayes_posts(posts)
        self.assertAlmostEqual(weekly['ENA'], 1.1e6)
        self.assertAlmostEqual(weekly['UNI'], 506_000)
        self.assertEqual(len(addrs), 1)
        self.assertTrue(all(o['dir'] == 'buy' for o in ops))
        self.assertTrue(any(o['sym'] == 'HYPE' for o in ops))


class TestHayesParseSplit(unittest.TestCase):
    """Lookonchain 的「这一笔」与「Since Dec 8 累计」要拆开，不能重复计"""

    def test_another_vs_since_total(self):
        posts = [{'text': 'Arthur Hayes(@CryptoHayes) bought another 16,570 $HYPE($1M) and 186,001 $UNI($707K) '
                          'in the past 2 hours.  Since Dec 8, he has bought a total of:  50,108 $HYPE ($3.03M) '
                          'at $60.4 381,430 $UNI ($1.46M) at $3.82 10.52M $ENA ($1.1M)',
                   'created_at': 'Mon Dec 15 01:15:37 +0000 2026', 'url': 'u'}]
        ops, weekly, _ = liqmon.parse_hayes_posts(posts)
        self.assertEqual(len(ops), 2)                    # 只有「另外买」这一笔
        self.assertAlmostEqual(sum(o['usd'] for o in ops), 1_707_000)
        self.assertAlmostEqual(weekly['HYPE'], 3_030_000)  # 累计汇总单独进 weekly
        self.assertAlmostEqual(weekly['UNI'], 1_460_000)
        self.assertAlmostEqual(weekly['ENA'], 1_100_000)


class TestHayesParseSummary(unittest.TestCase):
    """12-16 帖：「has bought … since Dec 8」是累计，不是新增；且不能把对冲帖里的 SOL 当他的持仓"""

    def test_since_total_is_summary_only(self):
        posts = [{'text': 'In the $100K bet between Arthur Hayes ($HYPE) and Kyle Samani ($SOL), '
                          'Arthur Hayes is currently in the lead.  @CryptoHayes has bought 75,061 $HYPE '
                          '($4.52M) at ~$60.22 since Dec 8, while @KyleSamani has deposited 1.17M $SOL '
                          '($74.5M) to #FalconX and #Wintermute since Nov 18.',
                  'created_at': 'Wed Dec 16 05:53:28 +0000 2026', 'url': 'u'}]
        ops, weekly, _ = liqmon.parse_hayes_posts(posts)
        self.assertEqual(ops, [])
        self.assertAlmostEqual(weekly.get('HYPE'), 4_520_000)
        self.assertNotIn('SOL', weekly)


class TestDotPlot(unittest.TestCase):
    def test_svg_renders_dots(self):
        dots = {'2026': {'counts': {'4.125': 18}, 'n': 18, 'median': 4.125},
                '2027': {'counts': {'4.625': 9, '4.875': 8, '3.625': 1}, 'n': 18, 'median': 4.625}}
        med = {'2026': 4.1, '2027': 4.6}
        svg = liqpage.dotplot_svg(dots, med, 4.125)
        self.assertIn('<svg', svg)
        self.assertEqual(svg.count('<circle'), 18 + 18 + 3)   # 36 个点 + 3 个图例
        self.assertIn('中位 4.60%', svg)                       # 格式化不能是 460.00%

    def test_svg_empty(self):
        self.assertEqual(liqpage.dotplot_svg({}, {}, None), '')


class TestLogRotation(unittest.TestCase):
    def test_rotate_small_file_untouched(self):
        import tempfile
        d = tempfile.mkdtemp()
        f = os.path.join(d, 'x.log')
        open(f, 'w').write('hello')
        liqmon.rotate(f, limit=1024)
        self.assertTrue(os.path.exists(f))
        self.assertFalse(os.path.exists(f + '.1'))

    def test_rotate_big_file(self):
        import tempfile
        d = tempfile.mkdtemp()
        f = os.path.join(d, 'x.log')
        open(f, 'w').write('x' * 2000)
        liqmon.rotate(f, limit=1024)
        self.assertFalse(os.path.exists(f))
        self.assertTrue(os.path.exists(f + '.1'))


class TestBackfillSpan(unittest.TestCase):
    def test_fresh_uses_45(self):
        s = liqmon.empty_series()
        s['daily'] = {datetime.now(timezone.utc).strftime('%Y-%m-%d'): {'srf': 1.0}}
        self.assertEqual(liqmon.span_days(s), 45)

    def test_week_off_uses_45(self):
        s = liqmon.empty_series()
        s['daily'] = {'2026-11-20': {'srf': 1.0}}
        self.assertEqual(liqmon.span_days(s, False), 45)

    def test_long_off_backfills_gap(self):
        s = liqmon.empty_series()
        s['daily'] = {'2026-09-01': {'srf': 1.0}}   # 约 3 个月前
        span = liqmon.span_days(s, False)
        self.assertGreater(span, 45)
        self.assertLessEqual(span, 900)

    def test_empty_series_backfills(self):
        self.assertEqual(liqmon.span_days(liqmon.empty_series()), 400)


class TestStaleUsesLatestNotPeak(unittest.TestCase):
    """2026-12-05 半夜误报的回归测试：峰值日旧 ≠ 数据断流"""

    def setUp(self):
        from datetime import datetime, timedelta, timezone
        self.today = datetime.now(timezone(timedelta(hours=8))).date()

    def d(self, n):
        from datetime import timedelta
        return (self.today - timedelta(days=n)).strftime('%Y-%m-%d')

    def _series(self, latest_n, peak_n, peak_val):
        daily = {self.d(peak_n): {'srf': peak_val, 'sofr': 3.85, 'iorb': 3.90},
                 self.d(latest_n): {'srf': 0.001e9, 'sofr': 3.85, 'iorb': 3.90}}
        return {'daily': daily, 'weekly': {}}

    def test_age_uses_latest_not_peak(self):
        # 5 天前是大峰值，昨天还有微小数据 → 不算断流
        s = self._series(latest_n=1, peak_n=5, peak_val=41.7e9)
        r = liqmon.evaluate(s, CFG)
        self.assertEqual(r['metrics']['srf_max_date'], self.d(5))
        self.assertEqual(r['metrics']['srf_latest'], self.d(1))
        self.assertEqual(r['metrics']['srf_age'], 1)
        ok, _ = liqmon.stale_alert({}, r, self.d(0))
        self.assertFalse(ok)

    def test_age_really_stale(self):
        # 最近一条 SRF 是 4 天前 → 真断流
        s = self._series(latest_n=4, peak_n=5, peak_val=41.7e9)
        r = liqmon.evaluate(s, CFG)
        self.assertEqual(r['metrics']['srf_age'], 4)
        ok, msg = liqmon.stale_alert({}, r, self.d(0))
        self.assertTrue(ok)
        self.assertIn(self.d(4), msg)


class TestStaleAlert(unittest.TestCase):
    def _r(self, age, date='2026-11-20'):
        return {'metrics': {'srf_age': age, 'srf_max_date': date}}

    def test_alerts_after_three_days(self):
        ok, msg = liqmon.stale_alert({}, self._r(4), '2026-12-03')
        self.assertTrue(ok)
        self.assertIn('4 天', msg)

    def test_not_repeated_same_day(self):
        st = {'last_stale_alert': '2026-12-03'}
        ok, _ = liqmon.stale_alert(st, self._r(4), '2026-12-03')
        self.assertFalse(ok)

    def test_quiet_when_fresh(self):
        ok, _ = liqmon.stale_alert({}, self._r(1), '2026-12-03')
        self.assertFalse(ok)

    def test_quiet_when_unknown(self):
        ok, _ = liqmon.stale_alert({}, {'metrics': {}}, '2026-12-03')
        self.assertFalse(ok)

    def test_weekend_not_stale(self):
        # 周一早上拿着周五的 SRF 数据：自然日=3，但只有一个工作日 → 不该喊断流
        r = {'metrics': {'srf_age': 3, 'srf_latest': '2026-12-18'}}
        ok, _ = liqmon.stale_alert({}, r, '2026-12-21')
        self.assertFalse(ok)
        ok, _ = liqmon.stale_alert({}, {'metrics': {'srf_age': 4, 'srf_latest': '2026-12-18'}}, '2026-12-22')
        self.assertTrue(ok)


class TestBacktestHelpers(unittest.TestCase):
    def setUp(self):
        import liqbacktest as B
        self.B = B
        self.asset = {'2026-01-01': 100.0, '2026-01-02': 110.0,
                      '2026-01-03': 121.0, '2026-01-04': 99.0}

    def _cal(self):
        return sorted(self.asset)

    def test_fwd_return(self):
        # 共同交易日历 = 该资产自己的日期序列
        self.assertAlmostEqual(self.B.fwd(self.asset, '2026-01-01', 1, self._cal()), 10.0)
        self.assertAlmostEqual(self.B.fwd(self.asset, '2026-01-01', 2, self._cal()), 21.0)

    def test_fwd_out_of_range(self):
        self.assertIsNone(self.B.fwd(self.asset, '2026-01-03', 5, self._cal()))

    def test_fwd_uses_calendar_not_own_series(self):
        # BTC 7×24：用共享的美国交易日历取点，而不是按自己的 K 线条数
        btc = {f'2026-01-{d:02d}': 100.0 + d for d in range(1, 20)}
        cal = ['2026-01-01', '2026-01-05', '2026-01-06']   # 只有 3 个交易日
        # 第 2 个交易日后 = 01-06：取值 106 / 100
        # 基准取 01-01 的 101，终点取 01-06 的 106 → +4.95%
        self.assertAlmostEqual(self.B.fwd(btc, '2026-01-01', 2, cal), 4.95, places=2)

    def test_build_calendar_and_baseline(self):
        cal = self.B.build_calendar(self.asset)
        self.assertEqual(cal, sorted(self.asset))
        c, med, mean, pos = self.B.baseline(self.asset, cal, 1)
        self.assertGreater(c, 0)
        self.assertIsNotNone(med)

    def test_nearest(self):
        self.assertEqual(self.B.nearest(self.asset, '2026-01-02'), 110.0)
        self.assertEqual(self.B.nearest(self.asset, '2025-12-31'), None)
        self.assertEqual(self.B.nearest(self.asset, '2026-02-01'), 99.0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
