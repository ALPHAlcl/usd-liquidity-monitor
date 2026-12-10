## 最新 FOMC 点阵图 + 新闻面（页面顶部）

页面顶部有一块自动更新的「FOMC 点阵图与新闻面」：

- **决议**：从美联储 press release 自动解析（加息/降息/维持、目标区间、投票结果）
- **点阵中位数**：解析官方 SEP 表格（`fomcprojtablYYYYMMDD.htm`），并和上一次 SEP 比较
- **逐点分布**：官方 SEP 的 PDF 里是矢量圆点，用 `fetch_sep.py`（可选依赖 PyMuPDF）抠出来 → `liq-dots.json`；没装 PyMuPDF 时自动跳过，页面标注「逐点分布暂缺」
- **新闻面**：从方程式新闻公开 REST API（`api.eqn.news`，免 key）自动筛最近 72 小时与联储/流动性相关的快讯

SEP 一年只发 4 次（3/6/9/12 月），所以平时这块基本不动；新 SEP 一发布，下一次运行（≤30 分钟）就会自动更新。

# 美元流动性监控 · USD Liquidity Monitor

按 Arthur Hayes 的「SRF → RMP」剧本，把美元流动性拆成**可观测、可复现、可回测**的指标，
用一个状态灯告诉你：现在只是资金面紧了，还是美联储真的要开始买短债了。

**0 token、0 成本、纯 Python 标准库、全部免 key 官方数据源。** 没有模型调用，没有第三方依赖。

```
SRF 用量飙升 → 联储临时接盘 → 准备金/RRP 缓冲耗尽 → 被迫买短债（RMP）→ 黄金先动、风险资产见底
```

## 它做什么

每 30 分钟拉一次官方数据，判断 5 条规则，输出一个状态灯；**只在灯变化或新规则出现时**弹通知，
并把结果写成一个单文件 HTML 汇总页（含大白话科普与缩写词典）。

| 灯 | 含义 |
|---|---|
| 🟢 绿 | 没有资金事件 |
| 🟡 黄 | 挤压/逼宫中：SRF 放量、利差走阔、持续挤压，或纳指跌破逼宫线——但联储还没动手 |
| 🔴 红 | 短债周增达标，联储**疑似**开始买短债（需核对官方公告） |
| ⚫ 灰 | 数据缺失或过期（没证据 ≠ 没压力） |

## 规则与阈值（都可在 `liq-config.json` 覆盖）

| 规则 | 条件 | 含义 |
|---|---|---|
| `SRF_STRESS` | SRF **近 5 个交易日峰值** ≥ 200 亿 | 有人正常渠道借不到钱 |
| `SPREAD_STRESS` | SOFR − IORB ≥ 10bp | 借钱成本高于存钱收益 |
| `STRESS_PERSIST` | SRF 连续 3 个交易日 ≥ 200 亿 | 不是月末临时性 |
| `BILLS_PURCHASE` | SOMA 短债持仓周增 ≥ 150 亿 | 联储疑似在买短债（RMP） |
| `EQ_BLOOD` | 纳指 ≤ 2026-03 低点 | 海耶斯说的「逼宫线」 |
| `DIVERGENCE` | 金/币 20 日 ≥ +3% 且 纳指 20 日 ≤ 0 | 他的买入信号（信号级，不改灯） |
| `BUFFER_THIN` | 准备金 < 3 万亿 且 RRP < 500 亿 | 背景：缓冲耗尽（不单独亮灯） |

## 数据源（全部免 key）

| 指标 | 来源 |
|---|---|
| SRF 每日操作结果 | 纽约联储 Markets API `/api/rp/results/search.json` |
| SOFR / EFFR / OBFR | 纽约联储 `/api/rates/...` |
| SOMA 持仓（含 bills） | 纽约联储 `/api/soma/summary.json` |
| IORB / 准备金 / TGA / RRP / 纳指 / 实际利率 / 美元指数 | FRED `fredgraph.csv` |
| BTC / 黄金 | Binance → Kraken → Coinbase 三路自动切换；金价优先 Yahoo `GC=F`，退 PAXG |

## ☁️ 24/7 云端模式（推荐，免费）

仓库自带 GitHub Actions 工作流，**不用自己的电脑常开**：

- 每 30 分钟自动拉数据、判规则、重新生成面板
- 面板自带 6 张自绘 SVG 图（SRF 柱状、利差折线、金/币/纳指归一化走势、90 日状态带、准备金/TGA、短债周增），无外部 JS/CDN
- 面板自动发布到 GitHub Pages，人人可看：
  - 面板：https://alphalcl.github.io/usd-liquidity-monitor/
  - 回测：https://alphalcl.github.io/usd-liquidity-monitor/backtest.html
- 运行状态用 Actions cache 持久化（不往仓库塞数据，仓库不会膨胀）
- 想收手机推送：仓库 Settings → Secrets 加 `LIQ_BARK_KEY`（Bark App）或 `LIQ_WEBHOOK_URL`（任意 webhook）

Fork 后要打开两处：Settings → Pages → Source 选 **GitHub Actions**；Actions 标签页允许 workflow 运行。

**GitHub Actions 的取舍（务必知道）**：
- 定时任务**不保证准时**，常见延迟几分钟到几十分钟（官方文档说明高负载时会排队）
- 公共仓库 60 天无提交会自动暂停 schedule，需要手动启用
- 单次任务最长 6 小时，我们的任务约 1 分钟
- cache 可能被回收（7 天不用），丢了会重新回补，不影响结果

## 安装（macOS 本地）

```bash
git clone https://github.com/ALPHAlcl/usd-liquidity-monitor.git
cd usd-liquidity-monitor
./install.sh            # 装到 ~/.xwatch/liq，注册两个 launchd 任务（30 分钟一次 + 每周回测）
```

装完：

- 汇总页：`~/.xwatch/liq/liq-history.html`
- 回测页：`~/.xwatch/liq/liq-backtest.html`
- 首次数据回补：`python3 ~/.xwatch/liq/liqmon.py --backfill`

不想用 launchd 也可以手动跑：

```bash
python3 liqmon.py              # 跑一轮
python3 liqmon.py --dry        # 只打印，不写文件
python3 liqmon.py --render     # 不联网，用缓存重画页面
python3 liqmon.py --offline    # 强制走缓存（断网环境）
python3 liqmon.py --calibrate  # 打印历史分位与建议阈值
python3 liqbacktest.py         # 重跑回测页
python3 liqcheck.py            # 页面一致性自查
python3 tests/test_liqmon.py   # 61 个离线单测
```

## 回测说了什么（诚实版）

把规则回放到 2021-12 至今的官方数据上（防前视：SOFR 用前一交易日、SOMA 用次日可用值）：

- ✅ **挤压时黄金强于 BTC**：SRF 放量触发后 60 日，黄金中位 **+15.1%**、BTC −10.5%
- ❌ **「买债 = 市场底」未获支持**：买短债触发 6 次，60 日后黄金中位 −9.5%、BTC −16.6%
- ⚠️ **背离信号短线无效**：金/币涨、纳指跌出现后，BTC 20 日中位 −2.x%（约抛硬币），60 日才转正

**这套东西能告诉你「资金面紧不紧、联储有没有动手」，不能告诉你「该买什么」。**

## 目录结构

```
liqmon.py       主程序：拉数 → 规则 → 通知 → 页面
liqpage.py      汇总页生成器（纯 SVG，无外部 JS，可离线打开）
liqbacktest.py  回测（重放到 2021-12 至今，含背离规则）
liqcheck.py     页面一致性自查（阈值/数字/过时句子/回测页新鲜度）
export_pdf.sh   用 headless Chrome 把页面导成 PDF
tests/          61 个离线单测（不需要网络）
docs/           设计说明、优化方案
```

运行数据（`liq-series.json` / `liq-state.json` / `liq-history.html` 等）都在运行目录，不进仓库。

## 已知局限

1. **SOFR 次日发布**：最新一行常常只有 SRF、没有利差（不是缺数据；周五的要等下周一）。
2. **SRF 每天两场**：上午场（美东 8:15）+ 下午场（13:30），北京时间晚上看到的当天数字可能只是上午场（页面会标「仅上午场」）。
3. **周度数据是周三快照**：月末/季末当天的尖峰可能不在任何一张快照里；bills 是存量，周增只是近似买入量。
4. **金/币只能看相对强弱**，证不了因果：金涨也可能来自央行购金或实际利率下行。
5. 阈值是人为设定（`--calibrate` 会给历史分位建议）。

## 免责声明

本项目是研究工具，不构成任何投资建议。数据来自公开接口，可能有延迟或错误；据此交易风险自负。

## 许可

MIT
