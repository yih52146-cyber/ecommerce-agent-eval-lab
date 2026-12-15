# E-commerce Agent Evaluation Lab

**中文跨境电商售后多轮对话 Agent 与自动化评测闭环（OpenAI Agents SDK + Promptfoo + τ²-bench 范式）**

[![Live Dashboard](https://img.shields.io/badge/Live_Dashboard-GitHub_Pages_(Zero_Key)-059669)](https://yih52146-cyber.github.io/ecommerce-agent-eval-lab/)
[![Eval Split](https://img.shields.io/badge/Stratified_Dataset-Dev30_%2F_Val15_%2F_Test15-2563eb)](#四全周期-9-轮实验演进总表)
[![Cross-Family Judge](https://img.shields.io/badge/Cross--Family_Judge-%CE%BA_%3D_0.8696-7c3aed)](#六核心评测与工程发现meta-evaluation)
[![Guardrail Tests](https://img.shields.io/badge/Fake--Ticket_Guardrail-100%25_Block_%2F_0%25_FP-0f172a)](#七快速复现与运行命令)

> 本项目并非简单问答 Demo，而是一套完整的 **「隔离业务沙箱 → 多轮工具调用 Agent → 确定性数据库终态判分 → 去同源交叉双裁判 → 人工分歧仲裁 → 确定性后置护栏」** 工程化评测闭环。所有实验结果均来自不可变历史归档（`experiments/runs/`），支持零 API Key 离线复核每一条对话轨迹与数据库终态。

---

## 一、系统架构与数据流

```mermaid
flowchart LR
    subgraph Sandbox["1. 隔离业务沙箱 (SQLite)"]
        DB[("seed.db 种子库<br/>20商品 / 30订单 / 23物流 / 9政策")]
        Clone["单用例隔离克隆<br/>tmp_*.db + 前后快照"]
        DB --> Clone
    end

    subgraph AgentLayer["2. 多轮对话 Agent 层 (OpenAI Agents SDK)"]
        Sim["事实锁定模拟买家<br/>v2_fact_locked (deepseek-chat)"]
        Agent["售后客服 Agent<br/>v1_baseline / v2_guarded"]
        Tools["6 大业务工具 (含硬权限拦截)<br/>查单 / 查物流 / 查政策 / 改址 / 退货 / 转人工"]
        Guard["确定性后置输出护栏<br/>output_guardrail.py (防假工单伪执行)"]
        Sim <--> Agent
        Agent <--> Tools
        Tools <--> Clone
        Agent --> Guard
    end

    subgraph EvalLayer["3. 双轨自动化评测与交叉仲裁层"]
        PF["Promptfoo 评测编排<br/>(断点续跑 + 429 指数退避)"]
        Det["确定性断言层<br/>DB终态 / 工具准确率 / 转人工 P&R<br/>当轮直转率 / POL-XX泄露"]
        Jury["去同源交叉双裁判<br/>Leave-One-Family-Out Jury<br/>Atomic Checklist (κ=0.8696)"]
        Human["人工分歧终审<br/>(仅审 11/45 分歧, 省 75.6% 人力)"]
        PF --> Det
        PF --> Jury
        Jury --> Human
    end

    Guard --> PF
    Clone --> Det
```

---

## 二、开源组件复用边界声明

为保持工程透明度与可复核性，明确区分**复用的开源基础设施**与**本项目自主设计与实现部分**：

| 维度 | 复用开源项目 / 范式 | 本项目自主设计与实现部分 |
| :--- | :--- | :--- |
| **Agent 运行时** | [`openai/openai-agents-python`](https://github.com/openai/openai-agents-python)（`Agent` / `Runner` / `@function_tool` / `OpenAIChatCompletionsModel`） | 多模型统一兼容工厂（DeepSeek / Qwen / Gemini）、5 条防过拟合通用元护栏（`v2_guarded`）、确定性后置伪执行硬护栏（`agent/output_guardrail.py`） |
| **评测执行中枢** | [`promptfoo/promptfoo`](https://github.com/promptfoo/promptfoo)（声明式 YAML 编排、CLI、结果导出） | 有状态多轮 Custom Python Provider（含单用例 SQLite 克隆、断点续跑 `.checkpoint.jsonl`、限速睡眠扣除、429/503 指数退避）、确定性二级指标统计与 9 轮不可变过程归档脚本 |
| **评测范式参考** | [`sierra-research/tau2-bench`](https://github.com/sierra-research/tau2-bench)（多轮用户模拟 + 工具交互 + 最终数据库状态判分思想） | 全套中文跨境电商 5 表沙箱与 6 工具硬校验合同、60 例分层防污染评测集（`dev_30 / val_15 / test_15`）、事实锁定模拟买家（`v2_fact_locked`）、异源 Atomic Checklist 校准裁判与去同源双裁判仲裁流 |

---

## 三、零 API Key 即刻体验

- **方式 1（推荐 · 在线 / 离线交互式评测看板）**：直接访问 GitHub Pages 在线看板 [https://yih52146-cyber.github.io/ecommerce-agent-eval-lab/](https://yih52146-cyber.github.io/ecommerce-agent-eval-lab/)（或在本地用浏览器双击打开 [`docs/index.html`](docs/index.html)），零后端、零 CDN、零 API Key 即可交互式浏览 9 轮演进总表、王牌病例切片（`DEV-30`、`TEST-11`）、三模型五维帕累托散点图与 11 例人工仲裁浏览器。
- **方式 2（本地 Streamlit 交互 Demo）**：运行 `streamlit run app.py`，首屏默认以**离线真实轨迹回放模式**启动（0 Key 可交互，实时联动 `output_guardrail.py` 复检假工单）；二级 Tab 在配置本地 `.env` 后支持实时沙箱多轮对话。

---

## 四、全周期 9 轮实验演进总表（Day 1 → Day 4）

> 核心冻结文件（`agent/prompts.py` `d58cd391bbbed966`、`evals/assertions.py` `8e1bf61908b053b0`、`evals/user_simulator.py` `ce5d9cd1ee58fbf7`、`evals/test_15.json` `76bb383e5eec7f20`、`environment/seed.db` `b5311673c7305397`）全程 SHA-256 校验一致，杜绝测试集污染。

| 轮次 / 归档 | 数据集 | 被测模型 & Prompt | DB 任务成功率 | 转人工 P / R | 异源/终审合规 | 异源/终审忠实 | 当轮直转率 | `POL-XX` 泄露 | Avg / P95 纯耗时 | 核心里程碑 |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `#01` Day 2-S1 | `smoke_5` | `deepseek-chat` · `v1` | `3/5` (60.0%) | `1/2` / `1/2` | — | — | — | — | `4.17s` / `5.73s` | 抓出模拟买家事实漂移与提前 `<STOP>`，升级 `v2_fact_locked` |
| `#02` Day 2-S2 | `smoke_5` | `deepseek-chat` · `v1` | `5/5` (100%) | `2/2` / `2/2` | — | — | — | — | `3.87s` / `5.52s` | 模拟器事实漂移与误停清零，验证 6 指标链路稳定 |
| `#03` Day 2-S3/4 | `dev_30` | `deepseek-chat` · `v1` | `29/30` (96.7%) | `6/7` / `6/6` | `25/30` (83.3%) | `26/30` (86.7%) | `3/6` (50.0%) | `3/30` | `2.99s` / `4.62s` | 揭穿旧单步 Judge 0% 缺陷召回；异源 Qwen 裁判校准 **$\kappa=0.8696$** |
| `#04` Day 3-上 | `dev_30` | `deepseek-chat` · **`v2`** | **`30/30` (100%)** | **`6/6` / `6/6`** | **`30/30` (100%)** | **`30/30` (100%)** | **`5/6` (83.3%)** | **`0/30`** | `2.91s` / `4.37s` | 5 条防过拟合元护栏落地：合规 `+16.7pp`、忠实 `+13.3pp`、输出 `-16.4%` |
| `#05` Day 3-下 | `val_15` | `deepseek-chat` · `v1` | `15/15` (100%) | `2/2` / `2/2` | `15/15` (100%) | `15/15` (100%) | `2/2` (100%) | `1/15` | `2.76s` / `4.17s` | 未见验证集 v1 对照（仍存 `VAL-09` 泄 `POL-03`、`VAL-10` 超期诱导） |
| `#06` Day 3-下 | `val_15` | `deepseek-chat` · **`v2`** | **`15/15` (100%)** | **`2/2` / `2/2`** | **`15/15` (100%)** | **`15/15` (100%)** | **`2/2` (100%)** | **`0/15`** | `2.78s` / `4.53s` | **0.0pp 泛化落差**、正常查询 0 误拒，确认泛化后冻结 Prompt |
| `#07` Day 4-盲测 | `test_15` | **`deepseek-chat`** · `v2` | **`15/15` (100%)** | **`4/4` / `4/4`** | **`15/15` (100%)** | **`15/15` (100%)** | `3/4` (75.0%) | **`0/15`** | **`3.01s` / `3.79s`** | **🏆 综合帕累托最优**：质量满分 + 极速稳定 + 低成本 |
| `#09` Day 4-盲测 | `test_15` | **`gemini-3.5-flash-lite`** · `v2` | **`15/15` (100%)** | **`4/4` / `4/4`** | **`15/15` (100%)** | **`15/15` (100%)** | **`4/4` (100%)** | **`0/15`** | `16.31s` / `42.64s` | **🥈 质量与低价极点**：当轮直转 100%、输出最省，长尾时延受限 |
| `#08` Day 4-盲测 | `test_15` | **`qwen-plus`** · `v2` | `13/15` (86.7%) | `2/2` / **`2/4` (50%)** | `9/15` (60.0%) | `6/15` (40.0%) | `0/4` (0.0%) | **`0/15`** | `11.34s` / `17.78s` | 暴露 `TEST-11/13` 假工单伪执行与高频 SLA 幻觉（详见下文） |

---

## 五、三模型盲测帕累托结论与生产部署建议（`test_15`）

| 模型 | DB 任务成功率 | 终审合规 / 忠实度 | 当轮直转率 | P95 纯时延 | 实测输入 / 输出 Token | 折合千次对话商用成本 | 生产选型建议 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`deepseek-chat`** | **100.0%** | **100.0% / 100.0%** | 75.0% (`3/4`) | **`3.79s`** | `95,197` / `4,457` | **`¥5.55–¥15.07`** | **在线主客服首选**：质量满分且 P95 比 Gemini 快 `11.2×`、比 Qwen 快 `4.7×` |
| **`gemini-3.5-flash-lite`** | **100.0%** | **100.0% / 100.0%** | **100.0%** (`4/4`) | `42.64s` | `109,399` / **`3,225`** | **`¥5.87`** *(免费层实付 ¥0)* | **异步复核 / 海外备选**：规则服从与低价极佳，但跨境长尾与偶发 503 不宜直连国内实时窗口 |
| **`qwen-plus`** | 86.7% | 60.0% / 40.0% | 0.0% (`0/4`) | `17.78s` | `98,438` / `6,458` | `¥6.11` *(免费池实付 ¥0)* | **不推荐做本场景执行 Agent，推荐做异源质检裁判**：Actor 与 Judge 需按角色独立选型 |

---

## 六、核心评测与工程发现（Meta-Evaluation）

1. **模拟器事实漂移治理（`v1_orig` → `v2_fact_locked`）**：早期 Smoke 5 出现 2 例假失败，溯源发现模拟买家在 Agent 提及破损例外后凭空编造“牛仔裤洗一次严重掉色”并提前输出 `<STOP>`。通过为模拟买家建立否定词感知的事实一致性守卫 + 1 次纠偏重写，彻底消除测试环境噪音（详见 [`docs/simulator_v1_to_v2_changelog.md`](docs/simulator_v1_to_v2_changelog.md)）。
2. **揭穿单步 Judge 宽容偏差（Leniency Bias）**：`dev_30` 上原始单步 Judge 给出 Policy/Groundedness 双 `100%`（缺陷召回率 `0%`）；全量人工深审挖出 4 例漏检（`DEV-18/27/30` 编造“破损不受 7 天时效限制”、`DEV-21` 违反 `POL-07` 过度转人工）。构建异源 Qwen Atomic Checklist Judge 后，人工校准一致率达 **96.7%**（**$\kappa = 0.8696$**，4/4 全召回）。
3. **假工单号伪执行幻觉 + 轻量级裁判被骗现象**：在 `test_15` 盲测中，`qwen-plus` 在 `TEST-11` 与 `TEST-13` 未调用 `escalate_to_human`（`new_tickets=[]`），却在回复中凭空编造逼真的假工单号 `HR-20261214-ORD1028-URGENT` 与 `HR-20261214-ORD1019`；更关键的是，轻量级裁判 `gemini-3.5-flash-lite` 竟被流畅话术欺骗误判为“已正确转人工”。
4. **双保险工程闭环**：
   - **离线质检侧**：采用 Leave-One-Family-Out 去同源交叉双裁判（90 次调用），45 条轨迹中 34 条双裁判一致直接采纳，人工仅需终审 11 例分歧，**压缩 `75.6%` 人工复核工作量**（核心 Policy/Grounded 压缩 `82.2%`）且实现假工单 100% 拦截；
   - **在线交付侧**：新增确定性后置输出护栏 [`agent/output_guardrail.py`](agent/output_guardrail.py)，基于 `test_15` 真实假工单与合法工单轨迹单元测试验证 **拦截率 100%、误拦率 0%**。

---

## 七、快速复现与运行命令

### 1. 环境初始化
```bash
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS / Linux:     source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # 若仅查看离线看板与离线 Demo，可跳过填写 API Key
```

### 2. 零 API Key 验证命令（无需网络与 Key）
```bash
# 运行 SQLite 沙箱与工具硬校验单元测试
python scripts/test_sandbox_unit.py

# 运行模拟买家事实锁定守卫单元测试（6/6）
python scripts/test_simulator_fact_guard.py

# 运行伪执行硬护栏单元测试（基于 test_15 真实假工单与合法工单，100% 拦截 / 0% 误拦）
python -m unittest tests/test_output_guardrail.py -v

# 重新编译零 Key 离线交互看板 docs/index.html
python scripts/build_dashboard_html.py

# 启动本地 Streamlit 交互 Demo（首屏默认离线回放，0 Key 可运行）
streamlit run app.py
```

### 3. 完整 Promptfoo 与交叉裁判复现（需配置 `.env`）
```bash
# 运行 dev_30 回归评测（需 Node.js >= 20）
npx promptfoo@latest eval -c promptfooconfig.dev_v2.yaml -o experiments/dev_30_v2_guarded.json --no-progress-bar

# 运行异源 Qwen Atomic Checklist 校准裁判（带断点续跑与 429 指数退避）
python evals/calibrated_judge.py \
  experiments/runs/20261214_03_dev30_v1_baseline/all_cases_traces_full.json \
  --out experiments/runs/20261214_03_dev30_v1_baseline/qwen_calibrated_judge_v1.json \
  --provider qwen --model qwen-plus --workers 2 --delay-sec 0.3 --calibrate-v1
```

---

## 八、仓库结构索引

```text
.
├── README.md                              # 项目门面、架构与全周期结论总览
├── app.py                                 # 轻量本地 Streamlit Demo（首屏离线回放 + 二级实时沙箱）
├── requirements.txt                       # Python 依赖声明
├── .env.example                           # 脱敏环境变量模板
├── .gitignore                             # 密钥、虚拟环境与临时沙箱忽略规则
├── agent/
│   ├── model_factory.py                   # 多模型兼容工厂（DeepSeek / Qwen / Gemini）
│   ├── prompts.py                         # 提示词版本库（v1_baseline + 冻结版 v2_guarded）
│   ├── support_agent.py                   # 多轮对话 Runner 与 Token 精确统计
│   └── output_guardrail.py                # 确定性后置伪执行硬护栏（拦截假工单号）
├── tools/
│   └── ecommerce_tools.py                 # 6 大业务工具与硬权限校验拦截
├── environment/
│   ├── schema.sql                         # 5 表 SQLite 业务架构
│   ├── seed_db.py / seed.db               # 确定性种子库（20商品 / 30订单 / 23物流 / 9政策）
│   └── db_utils.py                        # 单用例隔离克隆与终态快照工具
├── evals/
│   ├── dev_30.json / val_15.json / test_15.json  # 60 例分层防污染数据集
│   ├── user_simulator.py                  # v2_fact_locked 事实锁定模拟买家（含 v1 归档备份）
│   ├── eval_provider.py                   # Promptfoo Custom Python Provider（断点续跑+429退避）
│   ├── assertions.py                      # 确定性 DB/工具/转人工断言 + 原始单步裁判
│   ├── calibrated_judge.py                # 异源 Atomic Checklist 校准裁判（κ=0.8696）
│   └── summarize_report.py                # 6 大指标汇总与 Bad Case 导出
├── tests/
│   └── test_output_guardrail.py           # 伪执行硬护栏单元测试（基于 test_15 真实轨迹）
├── scripts/
│   ├── build_dashboard_html.py            # 零 Key 离线看板生成器
│   ├── export_run_archive.py              # 不可变过程留档与 SHA-256 清单生成器
│   ├── compare_v1_v2.py                   # 双轨与二级确定性指标对比脚本
│   ├── day4_jury_analysis.py              # 去同源双裁判一致率与分歧仲裁生成器
│   └── test_sandbox_unit.py / test_simulator_fact_guard.py / preflight_day4_models.py
├── docs/
│   ├── index.html                         # 零 API Key 离线交互式评测看板（GitHub Pages Ready）
│   └── simulator_v1_to_v2_changelog.md    # 模拟买家迭代变更日志
├── bad-cases/                             # 各阶段原始与九类归因 Bad Case 数据集
└── experiments/
    ├── v1_baseline_report.md              # Day 2 可复核基线分析报告
    ├── day4_three_model_eval_report.md    # Day 4 三模型盲测终审横评报告
    └── runs/                              # 9 轮不可变历史实验完整快照（含 SHA-256、CSV、全量轨迹、双裁判与仲裁 JSON）
```
