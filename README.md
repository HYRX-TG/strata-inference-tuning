# Strata 推理性能调优实战：从基线到最优解

> 一套可复现的本地大模型推理性能诊断与调优方法论，基于 RTX 5070 Ti Laptop (12GB) + Strata 引擎 + Qwen4-35B-A3B MoE 的实测数据。

[![Platform](https://img.shields.io/badge/platform-Windows%2011-blue.svg)](https://www.microsoft.com/windows)
[![GPU](https://img.shields.io/badge/GPU-RTX%205070%20Ti%2012GB-76b900.svg)](https://www.nvidia.com)
[![Engine](https://img.shields.io/badge/engine-Strata%200.1.83-green.svg)](https://github.com)
[![License](https://img.shields.io/badge/license-MIT-orange.svg)](LICENSE)

---

## 📌 这个项目解决什么问题

本地跑大模型时，经常会问：

- 我的推理引擎**现在跑多快**？TTFT / decode / prefill 各是多少？
- 网上那些**调优技巧**（投机解码、KV 量化、专家缓存……）对我的模型**到底有没有用**？
- 为什么别人同样的卡能跑 100+ tok/s，我只有 70？
- 到底该**改配置**，还是**换引擎**？

这个项目记录了**一次完整的真实调优过程**：从摸清引擎内部机制 → 建立性能基线 → 逐项验证优化假设 → 用数据推翻想当然的结论 → 给出最终最优解。

**核心结论出人意料：对这台机器，主流调优手段全部适得其反，原厂默认配置已是局部最优。真正的瓶颈不在配置，而在引擎架构本身。**

---

## 🔍 关键发现（TL;DR）

| 优化手段 | 理论收益 | 实测结果 | 结论 |
|---------|---------|---------|------|
| 加深投机解码 (`--spec 3→4`) | decode +25% | ❌ 显存挤压 | 失败 |
| 弹性显存 (`--vram-elastic`) | 防止 OOM | ❌ 专家缓存缩水 | 失败 |
| 大分块 prefill (`auto:16384`) | prefill +20% | ❌ -52% | 失败 |
| 会话缓存 | TTFT -80% | ❌ RAM 不足被禁用 | 失败 |

**基线（原配置）已经是最优**：decode 71 tok/s、prefill 1750-2000 tok/s，引擎自动开启了 Blackwell 架构的全部 12 个性能开关、MTP 投机解码、专家缓存、KV int8 分层驻留。

**真正的性能天花板来自引擎架构**：换用专为 Blackwell 设计的 Basalt 引擎（NVFP4 量化 + DFlash2 投机解码），同样硬件**实测热态 110-155 tok/s，峰值 181.7 tok/s（+70%~118%）**——见 [`docs/07-basalt-migration-results.md`](docs/07-basalt-migration-results.md)。

---

## 📊 实测性能基线

测试工具：Strata 官方 `strata_bench.py`，3 轮取中位数。

| 场景 | 指标 | 数值 |
|------|------|------|
| 短对话 | decode | 71.0 tok/s |
| 短对话 | TTFT | 0.43 s |
| 4K prompt | prefill | 1750.6 tok/s |
| 16K prompt | prefill | 1999.8 tok/s |
| Agent 多轮 | decode | 106.9 tok/s |
| Agent 多轮 | 缓存命中率 | 70.74% |

---

## 🗂️ 项目结构

```
strata-inference-tuning/
├── README.md                          # 本文件：项目概览与核心结论
├── LICENSE                            # MIT 许可证
├── .gitignore                         # 忽略敏感数据与临时文件
├── docs/                              # 完整分析文档（按调优流程顺序）
│   ├── 01-environment-discovery.md    # 第1步：摸清引擎与环境
│   ├── 02-baseline-benchmark.md       # 第2步：建立性能基线
│   ├── 03-optimization-hypotheses.md  # 第3步：提出优化假设
│   ├── 04-experiment-results.md       # 第4步：实测验证与失败分析
│   ├── 05-conclusions.md              # 第5步：结论与方法论
│   ├── 06-next-step-basalt.md         # 第6步：真正的出路——换引擎
│   ├── 07-basalt-migration-results.md # 第7步：Basalt 迁移实测（110-155 tok/s）
│   └── 08-context-length-tradeoff.md  # 第8步：256K vs 512K 上下文速度权衡
├── scripts/                           # 可复用的诊断脚本
│   ├── parse_metrics.py               # 解析引擎 metrics JSON
│   ├── probe_engine.sh                # 探测引擎参数与后端
│   └── run_benchmark.sh               # 运行基准测试
├── configs/                           # 配置文件（已脱敏）
│   ├── baseline.json                  # 原始最优配置
│   ├── experimental.json              # 用于对照实验的优化配置
│   └── README.md                      # 参数说明
├── results/                           # 原始实测数据
│   ├── baseline_bench.txt             # 基线基准输出
│   ├── optimized_bench.txt            # 优化配置基准输出
│   ├── metrics_sample.json            # metrics 端点样例（已脱敏）
│   └── engine_flags.txt               # 引擎全部参数表
└── assets/                            # 图表与截图
```

---

## 🚀 快速开始

### 1. 环境要求

```bash
# 硬件
GPU: NVIDIA RTX 5070 Ti Laptop (12GB) 或任意支持 CUDA 的 NVIDIA 显卡
RAM: >= 16GB（推荐 32GB）

# 软件
OS: Windows 11
Driver: R580+ （实测 616.92）
CUDA: 13.x
Python: 3.12（用于解析脚本）
```

### 2. 复现基线测试

```bash
# 启动 Strata 引擎后，运行官方基准
python scripts/parse_metrics.py http://127.0.0.1:8080/metrics

# 或运行完整基准套件（约 3-10 分钟）
bash scripts/run_benchmark.sh http://127.0.0.1:8080
```

### 3. 阅读完整分析

按顺序阅读 [`docs/`](docs/) 下的 8 篇文档，从环境探测到换引擎、上下文权衡的完整闭环。

---

## 💡 方法论价值

这个项目最有价值的部分不是具体数字，而是**调优方法论**：

1. **先测量，别猜**：用引擎自带 metrics 和 bench 工具建立可信基线
2. **一次只改一个变量**：对照实验，避免多参数耦合干扰归因
3. **用数据推翻假设**：直觉上的"优化"实测可能适得其反
4. **识别真正的瓶颈**：配置调优有天花板，架构差异才是数量级差距
5. **诚实地记录失败**：失败实验比成功更有参考价值

---

## ⚠️ 重要说明

- **本仓库不包含任何模型权重**。模型文件体积达数十 GB，超出 GitHub 限制。请参考引擎官方文档自行获取。
- 所有日志与配置已脱敏（去除主机名、IP、绝对路径中的用户名）。
- 实测数据基于特定硬件（RTX 5070 Ti Laptop 12GB），不同硬件结果会有差异。
- 引擎版本为 Strata 0.1.83，不同版本行为可能不同。

---

## 📄 许可证

MIT License - 详见 [LICENSE](LICENSE)

---

## 🙏 致谢

- Strata 引擎团队提供的内置 metrics 端点与基准测试工具
- engine-tuning-kit 项目提供的调优技术思路（虽然在本场景下不适用，但方法论有启发）

---

<div align="center">

**如果这个项目帮你少走弯路，请点一个 ⭐**

</div>

<!-- RELATED-PROJECTS-BLOCK -->

---

## 相关项目

- **qwen3-medical-sft** — 微调实战（本项目调优的对象所属的上游环节）
- **embroidery-agent** — 本地模型部署的 Agent 应用案例
- **aiops-roadmap** — LLM 落地生产环境的另一实战
- [个人主页与项目索引](https://github.com/HYRX-TG/HYRX-TG) · [技术博客](https://hyrx-tg.github.io/)
