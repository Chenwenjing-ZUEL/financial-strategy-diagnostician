# 财务战略诊断官 · 使用说明（给使用者）

> 版本 V4.4 · P1 完整课程版 | 本文件随 Skill 一起分发（V4.4：一键取数 + 严格按方案单一口径）

## 这是什么

输入一家 A 股上市公司名称/代码，自动完成：数据校验 → 财务战略矩阵计算（ROIC−WACC × SGR−g）
→ 历史迁移 → 同业对标 → 决策建议 → 生成一份可离线打开的单文件 HTML 诊断报告。

## 文档索引

| 文件 | 用途 |
|---|---|
| `README_使用者说明.md` | 本文件：怎么装、怎么用、数据从哪来 |
| `docs/分析新企业操作卡.md` | 换一家公司时的标准动作（一句话版 + 命令行版） |
| `docs/修改报告_V4.4.md` | 对照《Skill详细设计方案V4.3》的逐条验收、本轮修改清单与客观限制 |

## 安装（二选一）

**方式 A：DeepSeek Harness（或其他支持 SKILL.md 的 AI 工具）**
1. 把整个 `财务战略诊断官` 文件夹复制到你的技能目录：
   - DSH：`<你的工作区>\.dsh\skills\财务战略诊断官\`
   - 其他支持 Agent Skills 的工具：放入其 skills 目录（SKILL.md 为通用约定格式）
2. 对 AI 说："帮我做 XX 公司的财务战略诊断"，AI 会自动加载本 Skill 并按 V4.4 规则执行。

**方式 B：纯手动（不需要 AI 也能出报告）**
```bash
# 0. 取数（二选一）
python scripts/fetch_data.py --fetch 000333 --year 2025 --history 3 \
        --peers auto -o input.json             # 自动取数 + 自动筛同业（需联网）
#   同业也可手工指定：--peers 000651,600690
python scripts/fetch_data.py --template > input.json   # 或生成空骨架手工填数

python scripts/fetch_data.py input.json --validate   # 1. 校验（勾稽/单位/口径）
python scripts/calculate.py input.json -o result.json # 2. 计算（公式/象限/降级全自动）
python scripts/build_report.py result.json --analysis analysis.json  # 3. 出报告（分析可选）
```
只依赖 Python 3 标准库，无需安装任何第三方包；报告用浏览器打开即可，离线可用。

## 数据从哪来

- **一键取数（已验证可用）**：`fetch_data.py --fetch 代码 --year 年 --peers auto`（或手给同业代码），
  自动抓取东方财富公开接口的三大报表、财年末市值与 PB、分红方案、10 年期国债收益率，
  以及腾讯月度前复权行情（β 对沪深300 回归）；每个字段写入 `source/status/note`，报告附录自动展示。
- **手工补充**：接口取不到的字段（如受限资金、资本化利息）可手填；
  每个字段支持 `{value, status, source, note}`，缺失就留 null，程序不会补零。
- 取数口径（非经营资产成对剔除、有息负债构成、β 回归窗口）写在 `scripts/eastmoney_api.py` 文件头与
  `references/financial_rules.md` 第 11 节，换公司时保持一致。

## 输入格式速查

```json
{
  "meta": {"company": "贵州茅台", "code": "600519", "fiscal_year": 2025, "amount_unit": "亿元"},
  "years":  [{"year": 2025, "raw": {"revenue": 1688.38, "revenue_prev": 1708.99, "...": "..."}}],
  "peers":  [{"name": "同业A", "year": 2025, "raw": {"...": "..."}}],
  "assumptions": ["..."], "sources": [{"name":"","url":"","date":"","note":""}]
}
```
完整字段字典见 `references/financial_rules.md` 第 11 节；`examples/` 里有可直接跑的示例。

## 质量保证

- 计算全部由 `scripts/calculate.py` 确定性完成，AI 只负责解释与建议，**不会产生编造数字**；
- 自带测试：`python scripts/calculate.py --selftest` 与 `python tests/run_tests.py`（16 项用例，含四象限、降级与回归用例）；
- 缺失数据一律显示"未取得"并按 A—D 分级降级，不填零、不强行给结论；
- 本工具为课程财务诊断用途，不构成证券买卖建议。

## 常见问题

| 问题 | 处理 |
|---|---|
| 公司是银行/保险/券商 | 不适用（模型边界），会明确拒绝 |
| 分红公告还没出 | SGR 显示"未取得"，不默认为零 |
| 没有 β 数据 | 用月度行情自己回归（见 rules 第 2 节），或降级只报 X 维度 |
| 想加 5 年历史/更多同业 | 输入 JSON 里多放 years/peers 即可，图表自动适配 |
