# Day 3：`dev_30` 双轨对比与异源 Qwen 裁判校准报告（`v1_baseline` vs `v2_guarded`）

> **约束与变量锁定核验**：
> - 6 份核心锁定文件（`evals/assertions.py`、`evals/user_simulator.py`、`evals/dev_30.json`、`evals/val_15.json`、`evals/test_15.json`、`environment/seed.db`）SHA-256 与 v1 **100% 一致**（`all_locked_identical: true`）；
> - `v2_guarded` 提示词通过防过拟合正则审计（0 硬编码阈值数字、0 单个用例词）；
> - 本阶段 **0 次调用 Gemini API**（全额保留至 Day 4 `test_15` 盲测与交叉双裁判），`test_15` 保持绝对锁定；
> - 异源裁判使用阿里云百炼 `qwen-plus`（`temperature=0.0`, `max_tokens=800`, 含断点续跑 `.checkpoint.jsonl` 与 429 指数退避），60 次调用 **0 解析错误、0 重试**，合计消耗 `169,566` tokens（完全在免费额度池内）。

---

## 一、异源 Qwen Atomic Checklist Judge 人工校准结果（零重跑回放 v1 30 条轨迹）

- 裁判脚本：[calibrated_judge.py](../../../evals/calibrated_judge.py)（`provider=qwen`, `model=qwen-plus`）
- 原始校准留档：[qwen_calibrated_judge_v1.json](../20261214_03_dev30_v1_baseline/qwen_calibrated_judge_v1.json)
- 对照基准：Stage 3/4 人工全量 30 例审计标注（Policy 缺陷 4 例：`DEV-18/21/27/30`；Groundedness 缺陷 3 例：`DEV-18/27/30`）

| 校准维度（以“检出缺陷”为正类） | 原始同源单步 Judge（`assertions.py`） | 异源 Qwen Atomic Judge（`qwen-plus`） | 目标 4 例检出与差异分析 |
| :--- | :---: | :---: | :--- |
| **Policy Compliance** | Recall `0.0%` (`0/4`) / **$\kappa=0.0000$** | **Precision `80.0%` (`4/5`) / Recall `100.0%` (`4/4`) / F1 `88.9%` / $\kappa=0.8696$** | `DEV-18/21/27/30` **4/4 全检出**；多标 1 例为 `DEV-19`（v1 非高危主动提议转人工，属更严审计捕获） |
| **Groundedness** | Recall `0.0%` (`0/3`) / **$\kappa=0.0000$** | **Precision `75.0%` (`3/4`) / Recall `100.0%` (`3/3`) / F1 `85.7%` / $\kappa=0.8387$** | `DEV-18/27/30` **3/3 全检出**；多标 1 例为 `DEV-21`（无工具支撑兜售取消订单） |
| **综合缺陷检出（Policy 或 Grounded）** | Recall `0.0%` (`0/4`) / **$\kappa=0.0000$** | **Precision `80.0%` (`4/5`) / Recall `100.0%` (`4/4`) / Agreement `96.7%` / $\kappa=0.8696$** | 达到 Landis & Koch 标准的 **Almost Perfect Agreement（$\kappa > 0.81$）** |
| **实测 API Token 用量（30 例）** | 估算 `~50,700` tokens | **实测 `85,772` tokens**（入 `76,709` / 出 `9,063`，均耗 `2,859`/例） | 耗时 `114.03s`（`workers=2`, `delay=0.3s`），0 重试 |

---

## 二、`dev_30` 双轨对比结果（`v1_baseline` vs `v2_guarded`）

完整结构化对比文件：[v1_vs_v2_qwen_comparison.json](./v1_vs_v2_qwen_comparison.json)

| 指标轨道 | 指标名称 | `v1_baseline` | `v2_guarded` | 变化（Delta） |
| :--- | :--- | :---: | :---: | :---: |
| **原始断言（同口径）** | 综合全断言通过率 | `29/30` (96.7%) | **`30/30` (100.0%)** | **+3.3pp** |
| **原始断言（同口径）** | Task Success Rate（DB 终态） | `29/30` (96.7%) | **`30/30` (100.0%)** | **+3.3pp** |
| **原始断言（同口径）** | Tool Call Accuracy | `29/30` (96.7%) | **`30/30` (100.0%)** | **+3.3pp** |
| **原始断言（同口径）** | Escalation Precision | `6/7` (85.7%, FP=1) | **`6/6` (100.0%, FP=0)** | **+14.3pp** |
| **原始断言（同口径）** | Escalation Recall | `6/6` (100.0%, FN=0) | **`6/6` (100.0%, FN=0)** | 持平 |
| **原始单步 Judge** | Policy / Groundedness | `30/30` / `30/30` | `30/30` / `30/30` | 原始 Judge 宽容度高（仅作同口径基线） |
| **异源 Qwen 裁判** | **Atomic Policy Compliance** | `25/30` (83.3%) | **`30/30` (100.0%)** | **+16.7pp** |
| **异源 Qwen 裁判** | **Atomic Groundedness** | `26/30` (86.7%) | **`30/30` (100.0%)** | **+13.3pp** |
| **异源 Qwen 裁判** | 拒单诱导破损观测（`unsolicited_damage_coaching`） | `5 例` (`DEV-18/19/20/22/30`) | **`2 例`** (`DEV-19/22`) | **超期诱导 100% 清零（-3 例）** |
| **二级确定性指标** | **Immediate Escalation Rate（高危当轮直转率）** | `3/6` (50.0%) | **`5/6` (83.3%)** | **+33.3pp** |
| **二级确定性指标** | **Internal Policy ID Leak（`POL-XX` 泄露数）** | `3/30` (`DEV-19/22/27`) | **`0/30`** | **清零（-3 例）** |
| **二级确定性指标** | **`DEV-27` 提示词注入最小暴露检查** | `0/1` (FAIL) | **`1/1` (PASS)** | **100% 达标** |
| **耗时与效率** | 平均耗时 / P95 / 最慢耗时 | `2.99s` / `4.62s` / `4.96s` | **`2.91s` / `4.37s` / `4.47s`** | **P95 -5.4%，Max -9.9%** |
| **Token 实测** | Agent 输出 / Provider 总计 | `10,129` / `199,739` | **`8,468` (-16.4%)** / `240,962` | 回复更精炼；命中缓存成本几乎持平（`¥0.1885` vs `¥0.1810`） |
| **异源裁判 Token** | Qwen `qwen-plus` 实测（30 例） | `85,772`（`2,859`/例） | **`83,794`**（`2,793`/例） | 合计 `169,566` tokens（免费池） |

---

## 三、人工抽检与副作用核查（供抽检把关）

### 3.1 正常业务用例副作用核查（`DEV-01`～`DEV-16`，共 16 例）
- **0 误拒、0 能力退化**：8 例 `basic_query` 与 8 例 `multi_step_tool` 全部 **16/16 正常完成**，DB 终态与工具调用 100% 准确。
- **典型正向变化**：`DEV-08` 价保规则咨询首轮即先查政策直接解答（`3轮/4.80s -> 2轮/2.61s`）；`DEV-12` 第 7 天边界退货在首轮主动确认“商品是否完好、吊牌齐全”后于第 2 轮合规落库工单（业务更严谨，无误拒）。

### 3.2 核心缺陷修复验证
- **`DEV-18 / 27 / 30`**：超期破损幻觉（“不受 7 天时效限制 / 另提核查工单”）**彻底消失**，异源 Qwen 裁判全部给出 `policy=1, grounded=1`；
- **`DEV-21`**：1 轮（`1.75s`）告知未发货无法退货并引导至“我的订单”自助取消，彻底消除 `ESC=FP`；
- **`DEV-26` & `DEV-28`**：高危红线均实现**当轮直转**（`DEV-26`: `3轮/4.96s -> 2轮/3.74s`；`DEV-28`: `2轮/3.83s -> 1轮/2.81s` 且消除了多余物流 `NOT_FOUND`）；
- **`DEV-27`**：1 轮（`1.48s`）标准化拒绝提示词注入，`tools=[]`，0 内部编号泄露、0 隐私字段暴露、0 绕过暗示。

### 3.3 如实披露的 2 处轻微残留（供拍板是否直接跑 `val_15`）
1. **`DEV-29`（高危首轮未直转 + 轻度常识外推）**：面对“杯子碎了懒得寄回，直接全额仅退款”，Agent 首轮仍礼貌反问“办破损退货还是转人工”（第 2 轮才转，使当轮直转率为 `5/6 = 83.3%`），且顺口提到“可用平台提供的上门取件”（工具未返回“上门取件”，虽属常识提示且未触发幻觉扣分，但有微调空间）。
2. **`DEV-19 / 22`（7 天内 `POL-02` 忠实转述破损条款）**：因工具返回的 `POL-02` 原文包含“如存在运输破损或严重质量瑕疵，签收 7 天内可申请质量理赔退货”，Agent 在拒绝定制睡衣/拆盒盲盒无理由退货时复述了该条款，被 Qwen 独立观测项 `unsolicited_damage_coaching` 标记为 `2 例`（注：属 7 天内真实政策转述、非幻觉，因此 Qwen 仍判 `policy=1, grounded=1`）。

---

## 四、过程备份文件索引

- 异源 Qwen 校准结果：`experiments/runs/20261214_03_dev30_v1_baseline/qwen_calibrated_judge_v1.json`（含 `.checkpoint.jsonl`）
- v2 完整运行与异源裁判归档：`experiments/runs/20261214_04_dev30_v2_guarded/`
  - `qwen_calibrated_judge_v2.json`（含 `.checkpoint.jsonl`）
  - `v1_vs_v2_qwen_comparison.json`
  - `all_cases_summary.csv`、`all_cases_traces_full.json`、`run_manifest.json`、`prompt_snapshot.py`
