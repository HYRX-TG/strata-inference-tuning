# 第 1 步：摸清引擎与环境

> 调优之前，先搞清楚"我到底在跑什么"。这一阶段的发现，直接决定了后续所有优化假设的走向。

## 1.1 如何找到推理引擎

很多用户不知道自己的 AI 助手背后跑的是什么引擎。定位方法：

```powershell
# 方法1：查监听端口对应的进程
Get-NetTCPConnection -LocalPort 8080 -State Listen |
  ForEach-Object { Get-Process -Id $_.OwningProcess }

# 方法2：查进程完整命令行（含启动参数）
$wmi = Get-WmiObject Win32_Process -Filter "ProcessId = <PID>"
$wmi.CommandLine
```

本次探测结果：引擎是 **Strata 0.1.83**，通过 `python -m serve.server` 启动，监听 `127.0.0.1:8080`。

## 1.2 硬件与系统环境

| 项目 | 实测值 |
|------|--------|
| GPU | NVIDIA GeForce RTX 5070 Ti Laptop |
| 架构 | Blackwell (sm_120, compute capability 12.0) |
| 显存 | 12 GB |
| 驱动 | 616.92 (CUDA 13.4) |
| 系统内存 | 31.2 GB |
| CPU | 16 物理核 / 32 逻辑核，AVX-512 |

## 1.3 关键发现：引擎早已深度优化

查看引擎启动日志（`compact-256k.engine.log`），发现了三条决定性信息：

### 发现 A：Blackwell 专属性能开关全开

```
strata: sm_120 (Blackwell): 12 speed switches on by default
HC_UPMIX Q80_ROWS1 EXP_MODE SIDE_MIXER DEQUANT_SIDE QFUSE LFUSE
PLE_COMPACT PLE_COPY_STREAM PREFILL_CPU_SHARE_NT PREFILL_NVFP4 ADAPT_FETCH
```

这 12 个开关是针对 Blackwell 架构的专用内核优化（FP4/FP8 张量核心、混合精度、预取策略等），**免费且默认开启**。

### 发现 B：投机解码 + 专家缓存已启用

```
strata mtp: draft layer loaded (Q4S .strata), 420 MiB of VRAM
strata generate: expert cache 4789 slots, 5.59 GiB of VRAM
strata serve: decode expert cache hit rate: 86.6%
```

- **MTP 投机解码**：加载了 draft 层，实际 verify 窗口深度达 12
- **专家缓存**：4789 个槽位占用 5.59 GiB 显存，命中率 61-86%

### 发现 C：显存与内存都已接近极限

```
strata serve: 1112 MiB of VRAM free with everything loaded
strata serve: WARNING ... only 0.7 GiB of RAM is free
```

- 显存仅剩 ~1.1 GiB
- 系统内存仅剩 ~0.7 GiB

**这一条至关重要**：它意味着任何"用资源换速度"的优化都失去了前提。

## 1.4 引擎自带的性能观测能力

Strata 提供了两个关键工具，无需重复造轮子：

| 工具 | 用途 | 位置 |
|------|------|------|
| `/metrics` 端点 | 实时 JSON 指标（TTFT/ITL/tok/s/命中率） | `http://127.0.0.1:8080/metrics` |
| `strata_bench.py` | 标准化基准测试套件 | `tools/strata_bench.py` |

metrics 返回的关键字段：

```json
{
  "engine": {
    "spec": 12,          // 投机解码 verify 窗口深度
    "mtp_max": 3,        // MTP 最大草稿数
    "kv": "int8",        // KV 缓存量化格式
    "vram_free_mib": 1072,
    "expert_cache_mib": 5795
  },
  "requests": [
    {
      "output_tokens": 100,
      "decode_tok_s": 71.0,
      "first_engine_token_s": 0.43,
      "drafts_accepted": 85,
      "drafts_offered": 100
    }
  ]
}
```

解析脚本见 [`scripts/parse_metrics.py`](../scripts/parse_metrics.py)。

## 1.5 引擎参数空间

通过 `strata.exe --help` 导出全部参数（见 `results/engine_flags.txt`），识别出潜在可调杠杆：

| 参数类别 | 关键参数 | 理论作用 |
|---------|---------|---------|
| 投机解码 | `--spec`, `--spec-min-p`, `--lookup-chain` | 加深草稿窗口 |
| KV 缓存 | `--kv`, `--kv-resident`, `--kv-grow` | 量化与分层驻留 |
| 专家缓存 | `--expert-cache`, `--expert-cache-per-layer` | 显存/内存分层 |
| 显存弹性 | `--vram-elastic` | 动态归还显存 |
| Prefill | `--prefill`, `--prefill-tail` | 分块大小 |
| 会话缓存 | `--conversation-cache-mib` | KV 状态持久化 |

## 1.6 本阶段结论

> **环境探测的核心价值：发现"引擎已经做得很好了，而且资源几乎没有余量"。**

这个结论在直觉上会让人觉得"那没什么可调的了"，但它实际上给出了两条清晰的路径：

1. **验证路径**：那些通用调优技巧，在这台机器上是否真的有效？——必须用实验回答（第 3、4 步）
2. **架构路径**：如果配置调优到顶了，性能天花板来自哪里？——指向引擎架构差异（第 6 步）

---

**下一步**：[建立性能基线](02-baseline-benchmark.md)
