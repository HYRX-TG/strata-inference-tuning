# 配置文件说明

本目录包含两份配置，用于对照实验。均已脱敏（绝对路径替换为 `<MODELS_DIR>`）。

## `baseline.json` — 原始最优配置

生产环境实际使用的配置。这是经过实测验证的**局部最优解**。

关键参数：

| 参数 | 值 | 作用 |
|------|-----|------|
| `--kv int8` | int8 | KV 缓存量化，显存减半 |
| `--kv-resident 20480` | 20480 cells | KV 分层驻留（热数据在显存） |
| `--expert-cache auto` | auto | 专家缓存自动分配（实测 4789 slots / 5.59 GiB） |
| `--prefill 4096` | 4096 tokens | prefill 分块大小 |
| `--spec 2` | 2 | MTP 投机解码窗口（引擎内部实际扩展到 12） |
| `--max-context 262144` | 256K | 最大上下文 |
| `--ple-io direct` | direct | n-gram 表直接从 SSD 读，不占 RAM |

## `experimental.json` — 实验配置（已证明失败）

记录了那次全面退化的优化尝试。**保留是为了可复现性，切勿用于生产。**

改动了 6 处参数，结果 decode 和 prefill 双双腰斩。详见 [`docs/04-experiment-results.md`](../docs/04-experiment-results.md)。

## 使用方式

```bash
# 用基线配置启动引擎（端口 8080）
strata serve --config configs/baseline.json

# 用实验配置启动隔离实例（端口 8081），避免干扰主服务
strata serve --config configs/experimental.json
```

## 参数速查

完整的引擎参数表见 `results/engine_flags.txt`（由 `strata.exe --help` 导出）。

常用调优参数分类：

- **投机解码**：`--spec`, `--spec-min-p`, `--spec-long-ctx`, `--lookup-chain`
- **KV 缓存**：`--kv {fp16,int8,q4_0,fp8,k8v4}`, `--kv-resident`, `--kv-grow`
- **专家缓存**：`--expert-cache`, `--expert-profile`, `--expert-cache-per-layer`
- **显存**：`--vram-elastic`, `--vram-reserve-mib`
- **Prefill**：`--prefill`, `--prompt-cache`, `--short-read`
- **会话**：`--conversation-cache-mib`, `--conversation-cache-slots`
