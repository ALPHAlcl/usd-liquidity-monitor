# 美元流动性监控（海耶斯 SRF→RMP 剧本）

0 token、纯 stdlib、全部数据源免 key。每 30 分钟跑一轮，只在状态灯变化或新规则触发时推送通知。

## 最新 FOMC 点阵图 + 新闻面（页面顶部，自动更新）

- **决议**：自动解析美联储 press release（加息/降息/维持、目标区间、投票数）
- **点阵中位数**：解析官方 SEP 表格，跟上一次 SEP 对比（↑鹰派 / ↓鸽派）
- **逐点分布**：`fetch_sep.py` 用 PyMuPDF 从 SEP PDF 抠矢量圆点 → `liq-dots.json`（可选依赖；没装则页面标「逐点分布暂缺」，其余照常）
- **新闻面**：方程式新闻公开 REST（`api.eqn.news`，免 key）筛最近 72h 与联储/流动性相关的快讯
- SEP 一年 4 次（3/6/9/12 月），新 SEP 发布后 ≤30 分钟自动进页面

## 它在盯什么

Arthur Hayes 2026-12-02 原文思路：

> SRF 用量飙升 → 上次同样情况后联储用 RMP 重新撒钱 → 盯 12 月中旬是否恢复买短债
> → 那可能是市场底部的标志 → 黄金先动。

脚本把这条推理变成 5 个可观测规则 + 一个状态灯：

| 规则 | 条件 | 含义 |
|---|---|---|
| `SRF_STRESS` | SRF **近 5 个交易日的峰值** ≥ 200 亿（或 ≥ 近一年 90 分位且 ≥ 50 亿） | 资金面在挤。用窗口而不是单日，因为海耶斯看的是「飙没飙」：340 亿后回落到 26 亿，信号不该隔天就消失 |
| `SPREAD_STRESS` | SOFR − IORB ≥ 10bp | 借钱成本高于存钱收益 |
| `BUFFER_THIN` | 准备金 < 3.0 万亿 **且** RRP < 500 亿 | 缓冲垫没了，冲击直打银行 |
| `STRESS_PERSIST` | SRF 连续 3 个交易日 ≥ 200 亿 | 不是月末临时性，是结构性问题 |
| `BILLS_PURCHASE` | SOMA bills 周增 ≥ 150 亿 | **联储真的在买短债（海耶斯说的底部信号）** |
| `LEAD_CONFIRM` | 红灯亮起后，黄金 20 日涨幅 > BTC | 确认「金先动」这一步（背景，不判灯） |
| `EQ_BLOOD` | 纳指 ≤ 2026 年 3 月低点 | 海耶斯《黄仁勋福音》的「逼宫线」：他认为只有跌破这里联储才会恐慌（警示） |
| `DIVERGENCE` | 金 20 日 ≥ +3% 且 纳指 20 日 ≤ 0 | 他的买入信号：金涨纳指跌 = 印钞交易先于股票启动（绿色「信号」，不判灯） |
| `FOMC_WATCH` | 距 12 月 FOMC ≤ 3 天 | 提醒决议时点（北京 12/10 03:00，市场定价 +25bp 加息） |

状态灯：`绿灯=无压力` / `黄灯=挤压/逼宫中·等联储转向` / `红灯=买短债已启动` / `灰灯=数据不足`。

注意：**准备金/RRP 见底是「背景」不是事件**（`info` 级），单独出现不亮灯——RRP 见底是结构性的，
拿它当触发条件会让灯永远停在黄，失去信息量。

## 数据源（2026-12-03 实测全部可用）

| 指标 | 来源 | 频率 |
|---|---|---|
| SRF 每日操作结果 | `markets.newyorkfed.org/api/rp/results/search.json?operationTypes=Repo` | 日 |
| SOFR / EFFR / OBFR | `markets.newyorkfed.org/api/rates/...` | 日 |
| IORB | FRED `IORB` | 日 |
| 准备金 / TGA | FRED `WRESBAL` / `WTREGEN` | 周（H.4.1，周四） |
| RRP | FRED `RRPONTSYD` | 日 |
| SOMA 持仓（含 bills） | `markets.newyorkfed.org/api/soma/summary.json` | 周 |
| 黄金（GC=F，限流退 PAXG/USDT） | Yahoo chart / Binance klines | 日 |
| BTC | Binance `BTCUSDT` klines | 日 |
| 纳指 100 | FRED `NASDAQ100` | 日 |
| 10Y 实际利率 / 美元指数 | FRED `DFII10` / `DTWEXBGS` | 日 |

坑（都已在代码里处理）：

1. **`/api/repo/...` 已废弃**，任何地方访问都返回 400；新路径是 `/api/rp/...`，参数见 `markets-api.yml`。
2. **FRED 对浏览器 UA 的 urllib 请求会挂住不返回**，必须用 `curl/8.7.1` 这类 UA。
3. SRF 一天的用量是**多笔操作相加**（上午 + 下午），结果是操作结束后约 15 分钟才更新。
4. 校验过：按日汇总 `totalAmtAccepted` 得 2026-12-01 = 34.010B、近 12 个月峰值 2025-12-31 = 74.600B，与 Hayes 图上数字逐位吻合。
5. **断流判断用「最新数据日」，不是「5 日峰值日」**——2026-12-05 凌晨曾因拿峰值日(11-30)当最新日误报过断流；且有回归测试。

## 文件

运行目录：`~/.xwatch/liq/`（不要放桌面，launchd 受 TCC 限制）

```
liqmon.py          主程序：拉数 → 规则 → 通知 → 重画页面
liqpage.py         汇总页生成器（纯 SVG，无外链 JS）
liqbacktest.py     回测（重放规则到 2021-12 至今，含背离规则）
liqcheck.py        页面一致性自查（阈值/数字/过时句子，改动后必跑）
liq-series.json    日/周/价格序列缓存（增量 upsert，睡眠/关机漏掉的会自动补齐）
liq-state.json     状态灯 + 活跃规则 + 触发记录
liq-config.json    可选：阈值覆盖（不存在就用内置默认）
liq.log            人读日志
liq-history.html   汇总页
liq-backtest.html  回测页
tests/test_liqmon.py  60 个离线单测
```

## 用法

```bash
python3 ~/.xwatch/liq/liqmon.py              # 正常跑一轮
python3 ~/.xwatch/liq/liqmon.py --dry        # 只打印，不写文件不通知
python3 ~/.xwatch/liq/liqmon.py --render     # 不联网，用缓存重画页面
python3 ~/.xwatch/liq/liqmon.py --backfill   # 强制回补 400 天 SRF 历史
LIQ_NO_NOTIFY=1 python3 liqmon.py            # 不发通知
python3 ~/.xwatch/liq/tests/test_liqmon.py   # 跑单测
```

改阈值：在 `~/.xwatch/liq/liq-config.json` 写要覆盖的键，例如

```json
{ "srf_stress_abs": 30000000000, "bills_purchase_wow": 15000000000 }
```

（键名见 `liqmon.py` 的 `DEFAULTS`；单位是美元/bp/天。）

## 0 token 怎么保证

不是「我不去看」，是结构上就没有花钱的环节：

| 项 | 实际情况 | 怎么自查 |
|---|---|---|
| 依赖 | 全部 Python 标准库（`json`/`urllib`/`fcntl`/`signal`/`subprocess`），无 pip 包 | `grep -hE "^(import\|from) " *.py` |
| 密钥 | 无。唯一环境变量是测试开关 `LIQ_NO_NOTIFY` | `grep -nE "os.environ" *.py` |
| 模型 | 无任何 LLM / 付费 API 调用 | `grep -rniE "openai\|anthropic\|deepseek\|api_key" *.py` |
| 网络 | 每轮 14 个 HTTP 请求，全部官方免 key 接口 | 见下方计数脚本 |
| 成本 | **0 元 / 0 token**；不上报、不经过任何模型 | — |

```bash
# 数一轮到底发了几个请求
cd ~/.xwatch/liq && LIQ_NO_NOTIFY=1 python3 -c "
import liqmon; n=[0]; o=liqmon.http_get
liqmon.http_get=lambda *a,**k:(n.__setitem__(0,n[0]+1),o(*a,**k))[1]
liqmon.main(['--dry']); print('requests:',n[0])"
```

页面上的结论文字也是模板拼出来的（数字来自数据），不是模型写的，所以每次刷新都一致、可复现。

## 黄仁勋福音（2026-12-02 第二篇）怎么接进来的

《The Gospel According to Huang》给 SRF→RMP 剧本补了三个可观测点：

1. **逼宫线**：Nvidia=AI 的央行，其赊账卖卡 = AI 信贷。政治上断掉对华销售后，AI 央行开始收紧，
   纳指暴跌是联储出手的前提（他原话：纳指必须跌破 3 月低点联储才会恐慌）→ `EQ_BLOOD`。
2. **背离买入信号**：金/币涨、纳指跌 = 印钞交易先启动 → `DIVERGENCE`（绿色标签，不判灯）。
   他说：背离越强下注越大；没有背离就等。
3. **日程**：12/8-9 FOMC（北京 12/10 03:00 决议），市场定价 +25bp。剧本是先加息、后逼宫、明年 RMP。

背离规则回测（PAXG 代理金价，2021-12 至今）：

| 强度 | 次数 | BTC 5 日 | BTC 20 日 | BTC 60 日 | 金 60 日 |
|---|---|---|---|---|---|
| 全部背离 | 43 | +0.2%（51%↑） | −2.0%（37%↑） | +1.9%（58%↑） | +2.8%（60%↑） |
| 强背离（差 ≥ 8pp） | 13 | +1.2%（54%↑） | −0.4%（38%↑） | +1.9%（69%↑） | −0.3%（46%↑） |

结论照旧诚实：背离信号**短中期不显著**（20 日偏负），60 日方向才对；信号重叠、样本不独立。

## 回测与校准

```bash
python3 ~/.xwatch/liq/liqbacktest.py     # 生成 liq-backtest.html
python3 ~/.xwatch/liq/liqmon.py --calibrate   # 打印历史分位 + 建议阈值
```

回测把规则重放到 2021-12 至今（约 4 年），并注意了前视偏差：SOFR 用前一交易日、SOMA 用次日可用值。
最近一次结果：

| 规则 | 触发 | 黄金 20 日 | BTC 20 日 | 黄金 60 日 | BTC 60 日 |
|---|---|---|---|---|---|
| SRF 放量 | 5 次 | +4.2%（100% 正） | −2.3% | +15.1% | −10.5% |
| 利差走阔 | 12 次 | +3.4%（91% 正） | −0.5% | +13.3% | −18.1% |
| 买短债 | 6 次 | −4.1% | +5.6% | −9.5% | −16.6% |

**结论**：前半段（挤压时金强于币）在数据里成立；后半段（买债 = 市场底）**没有得到支持**。
这正是需要跟导师讲清楚的诚实结论，而不是拿它当预测工具。

## 资产确认层

黄金（Yahoo `GC=F`，被限流时自动退到 Binance 的 `PAXG/USDT`）、BTC（Binance `BTCUSDT`）、
纳指 100（FRED `NASDAQ100`）、10Y 实际利率（FRED `DFII10`）、美元指数（FRED `DTWEXBGS`）。
这一层只做确认，不参与判灯（`DIVERGENCE` 是信号标签，也不改灯）。

## 改动后的自检

```bash
python3 tests/test_liqmon.py    # 60 个单测
python3 liqcheck.py             # 页面一致性：阈值/数字/过时句子
./sync.sh                       # 单向同步到 ~/.xwatch/liq（唯一真源是这里）
```

## 页面上的「已知局限」

第十节明确标出四条边界，避免误读：

1. SOFR 比 SRF 晚一个交易日发布，最新一行常显示 `—`（不是缺数据）；
2. H.4.1 是周三快照，月末/季末当天的尖峰可能不在表里；bills 是存量，周增只是近似买入量；
3. 还没有黄金/比特币价格确认，无法自动验证「金先动」；
4. 只判断条件是否成立，不预测价格；阈值可改。

## 页面末尾的科普

`liq-history.html` 第七节是给不看代码的人写的大白话（一句话版本 + 三步逻辑 + 五个数字怎么读 + 三个误解），
第八节是使用方法（怎么打开、多久更新、怎么调阈值、怎么停），第九节是数据源健康。

## 运行方式与自动化

| 任务 | 频率 | 说明 |
|---|---|---|
| `com.user.liqmon` | 每 30 分钟 | 拉数 → 判规则 → 页面 → 必要时通知（14 源并行，约 20-25 秒） |
| `com.user.liqbacktest` | 每周日 03:00 | 重跑回测页，保持历史数据新鲜 |

- 日志轮转：`liq.log` 超过 2MB 自动滚成 `liq.log.1`
- 行情源自动降级：BTC/黄金 Binance → Kraken → Coinbase；金价优先雅虎 GC=F
- 网络预检：纽约联储 + FRED 双主机，任一通即在线（10s 超时）

## 断网/离线怎么扛

- 每轮先做 6 秒网络预检（打纽约联储一个接口）：不通就整轮走缓存，不会让 15 个源各自超时重试把一轮拖成 20 分钟
- 离线时页面照常生成，顶部显示「本轮生成时没有网络」横幅，健康区标注「离线：本轮走缓存」
- 网络恢复后下一轮自动补数（按缺口回补）
- 手动强制离线：`python3 liqmon.py --offline`（测试/无网环境专用，0 网络请求）

## 关机/盒盖怎么扛

- launchd `StartInterval 1800` + `RunAtLoad`：睡眠期间不跑，**唤醒后补跑一次**。
- 每次运行都**重拉最近 45 天**并与缓存合并，所以中间断几天也不会留洞。
- 每轮结束写 `.heartbeat`；页面超过 5 天没新数据会显示黄色提示条。
- 主程序用 `flock` 防并发，卡住的历史进程不会阻塞下一轮。
- 每个数据源独立 try/except，单源失败不影响其他源，也不会让整轮崩掉。

## 运维

```bash
launchctl bootout gui/$(id -u)/com.user.liqmon      # 停
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.user.liqmon.plist  # 启
tail -f ~/.xwatch/liq/liq.log                        # 看日志
```

桌面快捷方式：`~/Desktop/美元流动性监控.app`（AppleScript applet，双击打开汇总页）。

## 后续加思路

数据层和规则层是分开的：

- 新指标：在 `fetch_*` 里加一个函数，在 `merge_series` 里并入 `series['daily'|'weekly']`。
- 新规则：在 `evaluate()` 里 append 一条 `{'id': ..., 'level': 'warn'|'trigger', 'text': ...}`，
  再在 `liqpage.RULE_NAMES` 里给个中文名。状态机/通知/去重/页面全部自动生效。

## 可复现性（2026-12-14 起）

页面底部与回测页都带「可复现信息」：**口径版本 / 代码 commit / 数据区间 / 阈值指纹 / 生成时间**。

| 项 | 位置 | 说明 |
|---|---|---|
| 口径版本 | 回测页 | 回测方法变更时手动 +1（当前 `bt-2026.12.14.1`） |
| 代码 commit | 两页 | 优先 `GITHUB_SHA`/`LIQ_COMMIT`，其次 `liq-commit.txt`，最后读本地 git |
| 阈值指纹 | 两页 | 参与判灯的 6 个阈值排序后 sha1 前 8 位 |
| 数据血缘 | 主页 | 22 行表：字段 → 官方接口/Series ID → 频率 → 观测日含义 → 转换规则 |

回归测试（`python3 liqcheck.py`）会检查回测页四要素齐全；`tests/test_liqmon.py` 覆盖 RDE xlsx 解析、NFCI 指标、回测日历/基准。
