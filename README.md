<img width="605" height="484" alt="image" src="https://github.com/user-attachments/assets/205d75db-414d-43fb-a7e2-97687693fd0b" /><div align="center">

# Financial Strategy Diagnostician

### 财务战略诊断官

**From Financial Data to Strategic Decisions**

基于 AI Agent 与经典财务战略矩阵的上市公司智能财务诊断工具

![Version](https://img.shields.io/badge/Version-4.4.0-176F72?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.x-3776AB?style=flat-square&logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-A98B56?style=flat-square)
![Agent Skills](https://img.shields.io/badge/Agent-Skills-14283B?style=flat-square)
![Market](https://img.shields.io/badge/Market-A--Share-C0392B?style=flat-square)

[![Live Demo](https://img.shields.io/badge/Live_Demo-在线体验-176F72?style=for-the-badge&logo=github)](https://chenwenjing-zuel.github.io/financial-strategy-diagnostician/examples/eoptolink_2025_report.html)

[项目介绍](#项目介绍) · [核心功能](#核心功能) · [技术架构](#技术架构) · [快速开始](#快速开始) · [真实案例](#真实案例) · [质量保障](#质量保障)

</div>

---

## 项目介绍

**财务战略诊断官（Financial Strategy Diagnostician）** 是一个融合人工智能、公司财务理论与自动化数据分析的开源 Agent Skill。

项目以经典财务战略矩阵为核心，将传统财务分析中的数据收集、指标计算、价值创造评价、增长资金余缺诊断及战略决策建议整合为一套标准化、可复用、可追溯的分析工作流。

使用者只需输入一家非金融类 A 股上市公司的名称或证券代码，即可通过支持该 Skill 的 AI 工具完成财务诊断，并生成一份可离线交互的专业 HTML 报告。

> 让 AI 负责理解与解释，让 Python 负责计算与验证，让每一个财务结论都能够追溯至数据与公式。

## 核心功能

| 功能模块 | 核心能力 |
| :--- | :--- |
| Automated Data Collection | 自动获取上市公司公开财报、行情、分红及估值数据 |
| Financial Strategy Matrix | 基于 ROIC、WACC、SGR 与实际增长率完成战略定位 |
| Historical Analysis | 支持近 3—5 年历史迁移分析与关键转折识别 |
| Peer Benchmarking | 自动筛选可比企业，支持自定义同业名单 |
| Financial Diagnostics | 价值创造、增长能力、现金流、偿债与营运资金诊断 |
| AI-driven Recommendations | 基于量化证据生成财务战略建议 |
| Data Quality Control | A—D 级数据质量评价、勾稽校验与异常降级 |
| Interactive Reporting | 生成包含 10 个分析区块的单文件交互式 HTML 报告 |

### 设计特点

- **确定性计算**：核心财务指标由 Python 脚本计算，而非由大语言模型直接生成。
- **人机分工**：计算程序负责数据与公式，AI 负责解释、归因和决策建议。
- **证据可追溯**：记录数据来源、计算口径、估算参数及质量状态。
- **低部署成本**：核心脚本仅依赖 Python 3 标准库，无需安装第三方 Python 包。
- **离线报告**：HTML 内嵌样式、图表及结构化数据，无需部署服务器即可查看。
- **异常降级机制**：缺失数据不填零，不强行计算，不输出缺乏证据的战略结论。

---

## 技术架构

```mermaid
flowchart TD
    A["USER INPUT<br/>企业名称 / 证券代码"] --> B["AI AGENT<br/>企业识别与任务规划"]

    B --> C["DATA COLLECTION<br/>公开财报与行情数据"]
    C --> D["DATA VALIDATION<br/>标准化与勾稽校验"]
    D --> E["CALCULATION ENGINE<br/>确定性财务指标计算"]

    E --> F["STRATEGY MATRIX<br/>财务战略矩阵"]
    E --> G["HISTORICAL ANALYSIS<br/>历史迁移分析"]
    E --> H["PEER BENCHMARKING<br/>同业对标分析"]

    F --> I["AI DIAGNOSIS<br/>证据驱动的战略诊断"]
    G --> I
    H --> I

    I --> J["REPORT ENGINE<br/>HTML 报告生成"]
    J --> K["INTERACTIVE REPORT<br/>交互式财务战略诊断报告"]

    classDef navy fill:#14283B,color:#FFFFFF,stroke:#14283B
    classDef teal fill:#176F72,color:#FFFFFF,stroke:#176F72
    classDef gold fill:#A98B56,color:#FFFFFF,stroke:#A98B56
    classDef light fill:#F5F4F0,color:#14283B,stroke:#A98B56

    class A,B navy
    class C,D,E teal
    class F,G,H light
    class I,J navy
    class K gold
```

### 系统分层

| 系统层级 | 实现文件 | 职责 |
| :--- | :--- | :--- |
| Agent Instruction | `SKILL.md` | 任务触发、流程调度、异常处理与输出约束 |
| Data Layer | `eastmoney_api.py` | 公开数据采集、缓存、重试与来源记录 |
| Validation Layer | `fetch_data.py` | 字段标准化、数据骨架与勾稽校验 |
| Calculation Layer | `calculate.py` | 财务指标计算、象限判定与质量分级 |
| Knowledge Layer | `financial_rules.md` | 财务公式、分析规则与模型边界 |
| Presentation Layer | `build_report.py` | 报告构建、图表渲染与数据展示 |
| Testing Layer | `run_tests.py` | 自动化测试与异常场景验证 |

---

## 财务战略矩阵

Financial Strategy Matrix 是本项目唯一的核心战略定位模型。

横轴衡量企业的增长资金余缺，纵轴衡量企业的价值创造能力。

| 分析维度 | 计算公式 | 财务含义 |
| :--- | :--- | :--- |
| 价值创造维度 Y | ROIC − WACC | 投入资本回报率与加权平均资本成本之差 |
| 增长资金维度 X | SGR − g | 可持续增长率与实际销售增长率之差 |

### 四象限战略定位

| 价值创造 / 增长资金 | X < 0：增长资金压力 | X > 0：增长资金剩余 |
| :---: | :---: | :---: |
| **Y > 0：价值创造** | 增值型现金短缺<br/>要钱 | 增值型现金剩余<br/>花钱或分钱 |
| **Y < 0：价值减损** | 减损型现金短缺<br/>重组或出售 | 减损型现金剩余<br/>省钱、分钱 |

矩阵以未舍入数值判定象限，并设置 ±0.5 个百分点的临界提示区间。

需要注意，增长资金缺口不等同于现实现金短缺，价值创造也不意味着企业应当盲目扩张。所有战略判断均需结合现金流、偿债能力与企业实际经营情况进行交叉验证。

---

## 真实案例

### Case Study — 新易盛（300502）

**分析财年：2025 年｜所属行业：通信设备**

本案例由财务战略诊断官 Skill 实际运行生成，覆盖自动取数、财务指标计算、历史迁移、同业对标及财务战略诊断的完整工作流程。

| 核心指标 | 诊断结果 |
| :--- | ---: |
| 营业收入 | 248.42 亿元 |
| 归母净利润 | 95.32 亿元 |
| 投入资本回报率 ROIC | 72.56% |
| 加权平均资本成本 WACC（估算） | 10.75% |
| 可持续增长率 SGR | 102.50% |
| 实际销售增长率 g | 187.29% |
| 价值创造差额 Y | +61.81 pp |
| 增长资金差额 X | −84.80 pp |
| 经济增加值 EVA（估算） | 81.39 亿元 |
| 经营活动现金流 | 77.01 亿元 |
| 简化自由现金流 | 63.82 亿元 |
| 数据质量等级 | B |

**战略矩阵定位：增值型现金短缺**

新易盛在 2025 财年呈现出高价值创造与超高速增长并存的财务特征。投入资本回报率显著高于估算资本成本，但实际销售增长率也大幅超过可持续增长率。

值得关注的是，尽管理论增长资金差额为负，公司经营活动现金流仍能够覆盖资本开支，简化自由现金流达到 63.82 亿元，净有息债务为 −81.41 亿元。

这一案例体现了本项目的核心分析理念：财务战略矩阵是战略诊断的起点，而非最终结论。系统通过现金流、偿债能力及营运资金等指标进行交叉验证，避免将理论增长资金短缺直接等同于现实现金不足。

### 历史迁移分析

```mermaid
xychart-beta
    title "Eoptolink | Financial Strategy Evolution (2023–2025)"
    x-axis [2023, 2024, 2025]
    y-axis "Percentage Points" -150 --> 100
    line [6.25, 34.25, 61.81]
    line [18.41, -133.06, -84.80]
    line [0, 0, 0]
```

第一条曲线：价值创造差额 Y（ROIC − WACC）

第二条曲线：增长资金差额 X（SGR − g）

第三条曲线：零值基准线

| 财年 | 价值创造差额 Y | 增长资金差额 X | 战略定位 |
| :--- | ---: | ---: | :--- |
| 2023 | +6.25 pp | +18.41 pp | 增值型现金剩余 |
| 2024 | +34.25 pp | −133.06 pp | 增值型现金短缺 |
| 2025 | +61.81 pp | −84.80 pp | 增值型现金短缺 |

系统自动识别出 2024 年的关键战略转折：企业由增值型现金剩余转向增值型现金短缺。2025 年价值创造能力进一步增强，理论增长资金缺口有所收窄。

### 同业对标分析

本案例结合行业分类、主营业务、产业链位置及营收规模，最终选取五家可比企业。

| 企业 | ROIC | WACC | 价值创造差额 Y |
| :--- | ---: | ---: | ---: |
| 新易盛 | 72.56% | 10.75% | +61.81 pp |
| 中际旭创 | 42.71% | 12.07% | +30.64 pp |
| 天孚通信 | 42.33% | 10.06% | +32.27 pp |
| 移远通信 | 11.75% | 6.40% | +5.35 pp |
| 华工科技 | 11.15% | 8.53% | +2.62 pp |
| 光迅科技 | 9.30% | 7.43% | +1.86 pp |

由于光迅科技的相关分红数据未完整取得，系统不强行计算其 SGR 与增长资金差额，保留有效价值创造维度。

上述数据为项目实际运行生成的历史财务诊断结果，部分指标涉及估算与简化口径，不代表实时财务状况或证券投资建议。

更多案例请查看：[Examples](./examples/)

---

## 快速开始

### 方式一：作为 AI Agent Skill 使用

适用于 DeepSeek Harness 或其他支持 Agent Skills 格式、且具备相应脚本执行能力的 AI 工具。

**Step 1 — 下载项目**

点击仓库右上方 `Code → Download ZIP`，解压完整项目。

或者使用 Git：

```bash
git clone https://github.com/Chenwenjing-ZUEL/financial-strategy-diagnostician.git
```

**Step 2 — 安装 Skill**

将完整的 `financial-strategy-diagnostician` 文件夹放入对应 AI 工具的技能目录。

DeepSeek Harness 目录示例：

```text
your-workspace/
└── .dsh/
    └── skills/
        └── financial-strategy-diagnostician/
            ├── SKILL.md
            ├── scripts/
            ├── references/
            └── assets/
```

其他 AI 工具请参考对应平台的 Skill 安装规范。

**Step 3 — 开始分析**

在 AI 对话中输入：

> 帮我完成新易盛（300502）2025 年财务战略诊断，分析近三年财务战略矩阵迁移，结合光模块产业链筛选可比企业进行同业对标，最终生成交互式 HTML 诊断报告。

也可以使用以下指令：

- 帮我分析贵州茅台的财务战略矩阵。
- 比较新易盛与中际旭创的价值创造能力。
- 分析一家上市公司近五年的财务战略变化。
- 判断高增长企业的增长资金压力与财务战略方向。

### 方式二：直接运行 Python 脚本

无需 AI 工具也可以完成取数、计算和基础报告生成。

运行环境：Python 3。

在项目根目录打开终端。

#### 01. 自动获取财务数据

```bash
python scripts/fetch_data.py --fetch 300502 --year 2025 --history 3 --peers auto -o input.json
```

也可以手动指定可比企业：

```bash
python scripts/fetch_data.py --fetch 300502 --year 2025 --history 3 --peers 300308,300394,002281,000988,603236 -o input.json
```

#### 02. 校验数据

```bash
python scripts/fetch_data.py input.json --validate
```

#### 03. 计算财务指标

```bash
python scripts/calculate.py input.json -o result.json
```

#### 04. 生成 HTML 报告

```bash
python scripts/build_report.py result.json
```

如已有独立的 AI 分析文件，可使用：

```bash
python scripts/build_report.py result.json --analysis analysis.json
```

使用浏览器打开生成的 HTML 文件，即可查看完整诊断报告。

#### 离线测试

如果没有联网环境，可以使用项目自带的示例：

```bash
python scripts/build_report.py examples/result_demo_rich.json
```

也可以生成空白数据模板，手动填入财报数据：

```bash
python scripts/fetch_data.py --template > input.json
```

---

## 数据来源与质量控制

| 数据类型 | 来源 |
| :--- | :--- |
| 财务报表 | 东方财富公开数据接口 |
| 财年末市值与 PB | 东方财富公开数据接口 |
| 分红方案 | 上市公司公开分红数据 |
| 无风险利率 | 财年末 10 年期国债收益率 |
| 历史行情与 Beta | 腾讯月度前复权行情 |
| 人工补充数据 | 上市公司年报及正式公告 |

项目采用以下数据处理原则：

- 以年报和正式公告为最终核实依据。
- 保存字段来源、数据状态与计算口径。
- 不使用当前行情回填历史数据。
- 缺失数据保留为空，不默认填零。
- 对估算数据与简化口径进行明确标记。
- 取数结果设置 6 小时本地缓存。
- 接口异常时支持人工填数与降级分析。

### 数据质量分级

系统根据数据完整性、计算条件及校验结果自动评定 A—D 级数据质量。

当核心指标缺失或模型适用条件不满足时，系统保留可计算的部分，并披露限制，而非强制生成完整象限结论。

---

## 项目目录

```text
financial-strategy-diagnostician/
│
├── assets/                    # HTML 模板与视觉资源
├── docs/                      # 操作手册与版本验收文档
├── examples/                  # 示例数据与企业分析案例
├── references/
│   └── financial_rules.md     # 财务分析规则手册
├── scripts/
│   ├── eastmoney_api.py       # 公开财务数据采集
│   ├── fetch_data.py          # 数据标准化与校验
│   ├── calculate.py           # 确定性财务计算引擎
│   └── build_report.py        # HTML 报告生成引擎
├── tests/
│   ├── fixtures.json          # 测试数据
│   └── run_tests.py           # 自动化测试
├── SKILL.md                   # Agent Skill 核心指令
├── README.md                  # 项目说明
├── .gitignore
└── LICENSE
```

---

## 质量保障

### 自动化测试

```bash
python scripts/calculate.py --selftest
python tests/run_tests.py
```

根据 V4.4 版本验收记录：

| 验收项目 | 记录结果 |
| :--- | :--- |
| 财务公式复算 | 13 项一致 |
| 自动化测试 | 16 项，0 失败 |
| 四象限与边界判定 | 已验证 |
| 缺失数据与异常降级 | 已验证 |
| 真实企业全流程回归 | 美的集团（版本验收案例） |
| Skill 安装与实际运行 | 新易盛（独立使用案例） |
| HTML 报告结构 | 10 个区块 |

上述结果为 V4.4 开发验收记录，不代表持续集成的实时测试状态。

### 当前限制

- 部分财务字段尚未实现年报页码级溯源。
- WACC 与 Beta 涉及估算口径，应结合具体企业情况复核。
- 自动取数能力依赖外部公开数据接口的可用性。
- 同业筛选受到行业分类体系及有效样本数量影响。
- 企业配图尚未接入，移动端仍需更多真机验证。
- 暂不支持银行、保险、证券等金融企业。
- 暂不包含情景模拟、敏感性分析及三表预测功能。

---

## 版本记录

### V4.4.0

- 支持公开财务数据一键获取。
- 新增可比企业自动筛选。
- 完善字段级数据来源与质量记录。
- 新增数据缓存及异常重试机制。
- 增加历史迁移关键转折识别。
- 完善营收 CAGR、营运资金及净有息债务分析。
- 统一财务战略矩阵计算口径。
- 完善自动化测试及真实企业回归验证。

详细技术文档：[Docs](./docs/)

---

## 开源协议

本项目采用 [MIT License](./LICENSE)。

欢迎通过 Issues 提出问题、功能建议或财务计算口径方面的改进意见，也欢迎通过 Pull Requests 参与项目完善。

第三方数据及相关资源仍受其原有使用条款约束。

## 免责声明

本项目面向财务分析教学、学术研究与辅助财务战略诊断。

分析结果依赖数据来源、模型假设及估算口径，不构成证券投资建议、审计意见或专业财务咨询意见。

---

<div align="center">

### Financial Strategy Diagnostician

**Accounting × Artificial Intelligence × Financial Technology**

以数据理解企业，以模型辅助决策。

如果这个项目对你有帮助，欢迎点亮 Star。

[GitHub Repository](https://github.com/Chenwenjing-ZUEL/financial-strategy-diagnostician)

</div>
