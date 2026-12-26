# 拍卖大亨 · ZZZ 算法版

绝区零一条龙（OneDragon）的拍卖大亨插件衍生版：**通过识别游戏窗口里的棋盘和线索，估算整箱价值、价格区间和出价上限，推荐线索及竞拍预算**。沿用原插件的盘面识别、OCR、线索读取与自动化流程，把**估值、终拍限价、抢拍判定、线索信息价值**全部换成 [ZZZAuctionAdvisor](https://github.com/YuFeng049/zzz-auction-advisor) 的引擎来计算。

原插件：[auction-tycoon](https://github.com/yyRobin1134/auction-tycoon) by yyRobin1134（GPL-3.0）

本分支不重写自动化，只替换算法决策层。关闭「ZZZ 算法模式」开关即可回到原插件行为。

---

## 借用与致谢

本项目是上述两个项目的组合产物，算法与自动化分别归原作者所有：

### 1. ZZZAuctionAdvisor — 算法来源

- 仓库：<https://github.com/YuFeng049/zzz-auction-advisor>
- 本项目使用其 **1.4.2** 版引擎，负责：
  - 整盒价值估计（`ev_total`）、保守分位（`p15`）、较高分位（`p85`）
  - 终拍出价上限（`max_bid` / `raw_cap`，已扣除入场费、本局投入与风险余量）
  - 线索信息价值评分与线索竞拍上限（`score_clue` / `clue_max_bid`）
  - 提前竞拍判定（`rush_advice`）
  - 场次推断（`infer_tier_from_state`）

### 2. auction-tycoon — 自动化基础

- 仓库：<https://github.com/yyRobin1134/auction-tycoon>
- 本项目基于其 **1.2.56** 版，保留了：
  - 盘面轮廓识别、虚线藏品推断、图鉴匹配
  - 线索面板读取与 OCR 精度记录
  - 会话状态机、结算对账、对局记录与复盘
  - 悬浮窗框架、抢拍与终拍的点击时序
- 许可证：GPL-3.0（本分支沿用）

---

## 功能

| 环节 | 使用的算法 | 说明 |
| --- | --- | --- |
| 估价 | ZZZ `evaluate_board` | 显示保守 / 预测 / 较高三档，附带 ZZZ 的推理明细 |
| 终拍限价 | ZZZ `max_bid` | 只再受余额与手工上限约束，不再叠加原插件的扣减 |
| 抢拍判定 | ZZZ `rush_advice` | 抢拍费并入投入后交给引擎判断 |
| 线索购买 / 竞拍 | ZZZ `score_clue` + `clue_max_bid` | 每张卡的信息价值、竞拍上限由 ZZZ 给出 |
| 场次识别 | ZZZ `infer_tier_from_state` | 自动识别富豪场 / 新贵场并切换出价阶梯 |
| 悬浮窗 | ZZZ `advise` | 显示 ZZZ 原始建议、估价区间、线索推荐、场次与上限 |

### 场次自动识别

按 ZZZ 的规则，从画面客观数值判断场次，无需配置：

| 信号 | 判定 |
| --- | --- |
| 大厅文字「富豪场」/「新贵场」 | 按文字 |
| 线索商店单价 ≥ 5,500 | 富豪场 |
| 线索商店单价全部落在 1,500–4,500 | 新贵场 |
| 终拍加价按钮 `+500,000` | 富豪场 |
| 终拍加价按钮 `+250,000` | 新贵场 |
| 出价出现非 25 万整数倍 | 富豪场 |

识别后出价参数随之切换：

| 参数 | 富豪场 | 新贵场 |
| --- | --- | --- |
| 入场费 | 100,000 | 50,000 |
| 起拍价 | 600,000 | 250,000 |
| 加价步长 | 500,000 | 250,000 |
| 抢拍费（第 2/3/4 回合） | 30 万 / 20 万 / 10 万 | 15 万 / 10 万 / 5 万 |

线索单价只在**购买阶段**参与判断，竞拍阶段的数字是下一口报价，不用于推断场次。

### 风险档位

只影响出价上限，不改变对盲盒价值的判断。同一盘面实测：

| 档位 | 估价 | 终拍上限 |
| --- | --- | --- |
| 保守 `conservative` | 7,564,990 | 4,100,000 |
| 平衡 `balanced_agg` | 7,564,990 | 4,600,000 |
| 激进 `aggressive` | 7,564,990 | 5,600,000 |

（同一盘面实测；`p15` 均为 4,850,000，`p85` 均为 9,750,000。）

### 悬浮窗

游戏左上角的置顶面板，防截图（`WDA_EXCLUDEFROMCAPTURE`），随游戏窗口移动，切到后台或本局结束时隐藏。

```
⚠️ 早开盘(仅明42%) 可跟到 60万 (上限 560万)      ← ZZZ 原始建议
估价 756.5万  保守 485.0万 ~ 975.0万              ← ZZZ 估值
建议选第 1 条                                      ← ZZZ 线索推荐
富豪场 · 上限 560.0万                              ← 场次与上限
[富豪场] 估 756万 | 上限 560万 | 揭示 42% | ...    ← ZZZ 推理明细
✓ #1 所有Z级藏品的总数量为？件 上限 13.3万          ← 每张线索的评分与上限
```

---

## 安装

### 前置条件

- 一条龙 2.6.1 或更新版本
- 游戏简体中文，客户区 1920×1080
- Windows 10 2004（build 19041）或更新版本（悬浮窗防截图需要）
- 无需单独安装 Python 3.12：发布包内置运行时，首次使用会自动解压

### 步骤 1：安装插件

在 [Releases](https://github.com/sr420r/auction-tycoon-zzz/releases/latest) 下载 `auction_tycoon_zzz.zip`，在一条龙的「插件 → 插件管理 → 导入 ZIP」中安装。

发布包是标准的 OneDragon 插件包：ZIP 顶层为 `auction_tycoon_zzz/`，内含 `plugin.json`、`factory.py`、`const.py` 等全部文件，以及 `zzz_engine/` 下的引擎数据文件和 Python 3.12 运行时压缩包。

源码仓库根目录只有一个插件包 `auction_tycoon_zzz/`；根目录的 `README.md`、`LICENSE`、`.github/workflows/` 是仓库配套文件，不会进入发布包。

启动一条龙后，在「应用运行」里应能看到「拍卖大亨·ZZZ算法版」。

### 步骤 2：确认引擎文件（已随包附带）

`auction_tycoon_zzz/zzz_engine/` 下随包附带 ZZZAuctionAdvisor 1.4.2 的引擎文件，以及两个 Python 3.12 运行时压缩包：

| 文件 | 大小 | SHA256 |
| --- | --- | --- |
| `auction_capture_bootstrap.dat` | 599,635 B | `aad7545ab114c14b8387a2de3342fc5b42f8569a43a16a536396773af82947ff` |
| `strategy.dat` | 179,332 B | `4bf53ca2cfba3b74335587874ada218c670d573ab0e7e40f0cf0ed336a678120` |
| `tier_rules.dat` | 8,345 B | `fb835656d8e08934c6781586e5c741d49cb81cf4b3e47ad0697fb28780d6da8e` |
| `packed_assets.dat` | 1,708,737 B | `b64565488340962e8013248afc75a1fdf0cb140d7b696c3f2d2dd7b715a0f612` |
| `build_config.dat` | 174 B | `a8f1cdfe799797178b9c2ea89e3b7fa8d4e1d8839ddb79268318fe8bbfc780e0` |
| `python312_part1.zip` | 6.03 MB | 运行时（解释器与 DLLs），`ad97eb3f87c74a2a26ca401529c87c905874813bee1136ebf90273c5e4953c28` |
| `python312_part2.zip` | 2.55 MB | 运行时（标准库 Lib），`759e8e788b0126dd33f487304b4775c4fafc40c2c31639f22b4b1f5fef7cb8eb` |

引擎文件是 ZZZAuctionAdvisor 1.4.2 的 Python 3.12 编译产物，带标准 `.pyc` 文件头；扩展名用 `.dat` 是为了不把编译缓存打进插件包。`zzz_worker.py` 用 Python 自带的无源码加载器（`importlib.machinery.SourcelessFileLoader`）导入它们，等价于 `import` 一个已编译模块，插件源码里没有反序列化或动态执行。查找顺序为 `.dat`、`.pyc`、`.bin`。

运行时拆成两个压缩包是为了让插件包里的每个条目都保持在插件市场 8 MB 的单条目扫描上限以内；首次调用时由 `zzz_engine_client.py` 依次解压到 `zzz_engine/python312/`，解压完成后写 `.runtime_ready` 标记，中断后会自动重做。

缺少引擎文件时插件不会崩溃：会记录一次告警并回退到原拍卖大亨算法。

### 关于 Python 3.12

一条龙运行在 Python 3.11 上，无法直接加载 3.12 的引擎字节码，因此插件用常驻子进程方式调用 3.12 解释器。解释器查找顺序（见 `zzz_engine_client.py`）：

1. `zzz_engine\python312\python.exe`（随包两个运行时压缩包首次使用时解压出的运行时）
2. 当前环境的 `python.exe`
3. 本机 PATH / 常见位置里的 `python312`、`python3.12`、`python`

每个候选都会探测版本，只有 3.12 才会被选用。

### 步骤 3：启动

进入对局后，在一条龙的「应用运行」中启动「拍卖大亨·ZZZ算法版」。

首次调用约需 0.4 秒冷启动（含首次解压运行时），之后每次约 1–2 ms。

---

## 配置

应用设置（齿轮）中新增三项：

| 设置 | 默认 | 说明 |
| --- | --- | --- |
| ZZZ 算法模式 | 开启 | 关闭后完全回到原拍卖大亨算法 |
| ZZZ 代理人 | 通用 | 星见雅 / 叶瞬光 / 通用，影响线索与风险模型 |
| ZZZ 风险档位 | 保守 | 保守 / 平衡 / 激进，只影响出价上限 |

原有设置（自动操作、线索预算、终拍上限、预留利润、悬浮看板、自动抢拍等）保持不变。

---

## 算法对接说明

### 数据映射

拍卖大亨的盘面与线索被转换成 ZZZ 的 `state`：

| 字段 | 来源 |
| --- | --- |
| `board.items[].rarity` | 藏品品质，未知为 `U` |
| `board.items[].feasible_shapes` | 按黑格掩码重建的虚线候选形状 |
| `spent` | 本局线索投入（不含入场费） |
| `round_num` | 当前回合 |
| `est_low` / `est_high` | 局内「参考估值」区间 |
| `text_clues` | 已读线索转成的 ZZZ 句式 |

线索句做了两处归一化：小写品质字母（`z级` → `Z级`）、半角问号（`?` → `？`），因为 ZZZ 的解析器只认大写与全角写法。

### 语义对齐

- ZZZ 的 `max_bid` 已扣除入场费、本局投入与风险余量，因此插件**不再**二次扣减 `ENTRY_FEE`、花费或预留利润。
- 超价、领先、抢拍费等状态按 ZZZ 读取的字段名传入，不做额外换算。
- ZZZ 返回失败时回退原算法，并记录一次告警；失败后 5 秒内不重试。

---

## 已知限制

- **线索购买偶发「未读回结果」**：已观察到一次（第 2 回合），点击已发出但购买未成交，超时后本局该卡不再重试。原因尚在排查。日志关键字：`本轮线索购买未读回结果`。
- **抢拍前置条件**仍使用原插件的「私有线索优势」与第 2/3 回合限制，之后才询问 ZZZ；ZZZ 自身的「保守估值优势需覆盖抢拍费」「角色-回合配对」两项检查未接入。
- **场次切换瞬间**会清空按旧阶梯算出的挂起决策（拟价调整、已预扣出价），已提交的出价不受影响。
- 目前仅在离线环境用历史对局验证过与引擎直算的一致性；新贵场的实机点击路径尚未验证。

---

## 与上游的差异

只改了算法决策层。以下模块与原插件 `auction_tycoon` 逐字相同：

`board.py` `screen.py` `session.py` `recorder.py` `settlement.py` `valuation.py` `simulator.py` `voi.py` `clue_policy.py` `clue_decision.py` `facts.py` `local_ai.py` 等。

被修改的：

| 文件 | 改动 |
| --- | --- |
| `app.py` | 接入 ZZZ 引擎调用、场次识别、悬浮窗建议刷新 |
| `strategy.py` | 出价参数按场次切换（`TierRules`）；`Evidence` 增加 ZZZ 字段 |
| `screen.py` | 加价按钮按屏幕实际数值识别，兼容两种场次 |
| `hud.py` | 悬浮窗增加建议、场次、线索行；失败原因写入日志 |
| `config.py` / `auction_app_setting.py` | 新增三项设置 |
| `const.py` / `plugin.json` | 独立插件 ID 与名称 |
| `zzz_algorithm.py` | **新增**，拍卖大亨数据模型 ↔ ZZZ 引擎的桥接 |
| `zzz_engine_client.py` | **新增**，3.11 侧的常驻 worker 客户端，负责解压并查找 Python 3.12 |
| `zzz_worker.py` | **新增**，3.12 侧的 JSON-lines worker |

---

## 实现说明（供审核参考）

- **子进程**：`zzz_engine_client.py` 用 `subprocess` 启动 `zzz_engine/python312/python.exe`（或本机 Python 3.12）运行 `zzz_worker.py`。一条龙自身是 Python 3.11，而引擎是 3.12 字节码，无法在主进程内加载。子进程只通过 stdin/stdout 收发 JSON 行，不读写其他文件，不联网。
- **引擎加载**：随包引擎文件是上游 ZZZAuctionAdvisor 1.4.2 的编译产物（上游未公开源码），带标准 `.pyc` 头，由 `importlib.machinery.SourcelessFileLoader` 导入——这正是 `import` 加载已编译模块时使用的机制。插件源码里没有 `marshal`、`exec`、`eval`。
- **运行时**：`python312_part1.zip` / `python312_part2.zip` 是官方 Python 3.12.14 运行时（不含任何第三方包），各自小于 8 MB，首次使用时解压到插件自己的 `zzz_engine/python312/` 目录。
- **网络**：插件不发起任何网络请求，`risk` 未申报 `network`。
- **内嵌数据**：`board.py` 里六段 base64+zlib 字符串是六种品类图标的 50×50 掩码模板（取自游戏图鉴），导入时解压成布尔掩码供模板匹配，是纯数据，不包含也不参与任何代码执行。

### 风险标签与实际行为

| 标签 | 插件里对应的行为 |
| --- | --- |
| `automation` | 自动点击加价、抢拍、购买线索等模拟操作 |
| `ocr` | 用一条龙自带的 OCR 读取盘面与线索文字 |
| `filesystem` | 读写插件数据目录（对局记录、结算样本、裁图）与插件自身目录（首次解压运行时） |
| `process` | 启动随包 Python 3.12（或本机 3.12）子进程运行 `zzz_worker.py`；悬浮窗用 Win32 接口读取游戏窗口位置并置顶自己的面板 |
| `yolo` | `local_ai.py` 用 onnxruntime 加载随包 ONNX 模型，做已揭示藏品的视觉识别与估值校准 |

未申报 `network`、`account`、`clipboard`：插件不发起网络请求，不涉及账号凭据，不读写系统剪贴板。

---

## 仓库结构

```
auction-tycoon-zzz/
├── .github/workflows/        # validate.yml（每次推送校验）、release.yml（推 v* tag 发版）
├── LICENSE
├── README.md
└── auction_tycoon_zzz/       # 插件包目录（= APP_ID = plugin.json.id）
    ├── __init__.py
    ├── plugin.json
    ├── const.py / factory.py
    ├── app.py 等插件源码与资源
    ├── ml/                   # 本地小 AI 模型
    └── zzz_engine/           # 引擎 .dat 文件与 python312_part1/2.zip
```

发版：推送 `v<version>` tag（例如 `v1.2.59`），GitHub Actions 会运行官方校验与打包脚本，生成 `auction_tycoon_zzz.zip` 并创建 Release 附件。`versionCode` 每次发版必须递增。

---

## 许可

- 本项目代码：GPL-3.0-only（继承 auction-tycoon）
- ZZZAuctionAdvisor 引擎：版权归其作者，按其分发条款使用
- 游戏图鉴与相关素材：权利归原权利人

详见 [LICENSE](LICENSE) 与 [auction_tycoon_zzz/ASSETS.md](auction_tycoon_zzz/ASSETS.md)。
