# 第 8 步：上下文长度与速度的权衡实测（256K vs 512K）

> 同一个模型、同一张卡，只改 `--max-context`，速度差多少？这一篇给出实测数据。

## 8.1 测试条件

| 项目 | 配置 |
|------|------|
| 引擎 | Basalt 0.8.0 |
| 模型 | Qwen4-35B-A3B NVFP4（19.8 GiB） |
| 硬件 | RTX 5070 Ti Laptop 12GB + 31GB RAM |
| KV | int8 |
| 其他 | `--kv-resident 20480 --ple-io direct --max-running 1` |
| 唯一变量 | `--max-context 262144` vs `524288` |

测试内容：短对话 2 轮（每轮生成 64 tokens）+ 长 prompt 2 个（约 4K / 12K tokens）。

## 8.2 实测结果

| 场景 | 256K 配置 | 512K 配置 | 变化 |
|------|-----------|-----------|------|
| 短对话 decode（热） | **115-162 tok/s** | 39-58 tok/s | **-64%** |
| 短对话 TTFT | 0.17-0.48s | 0.31-1.33s | +82% |
| 4K prompt prefill | 844 tok/s | 700 tok/s | -17% |
| 4K prompt decode | 32.0 tok/s | 21.3 tok/s | -33% |
| 12K prompt prefill | **2429 tok/s** | 1333 tok/s | **-45%** |
| 12K prompt decode | 74.5 tok/s | 59.2 tok/s | -21% |

## 8.3 为什么 512K 慢这么多

关键在**内存挤压**。两次启动的资源分配对比：

| 指标 | 256K | 512K |
|------|------|------|
| KV 显存 | 0.6 GiB | 0.9 GiB |
| RAM 专家池 | **2.7 GiB** | **0.5 GiB** |
| SSD 上的专家 | 5225 个（8.6 GiB） | **6919 个（11.4 GiB）** |

启动日志：

```
# 256K
[server] loaded 10.8GiB  cuda0=8.1GiB ram=2.7GiB
[server] warning: 5225 experts on SSD (8.6 GiB)

# 512K
[server] warning: the whole complement does not fit in RAM
                 (the RAM has no room for any expert of the complement)
[server] placed ram 0.5GiB
[server] warning: 6919 experts on SSD (11.4 GiB)
```

512K 的 KV 多吃 0.3 GiB 显存，把本就紧张的 RAM 专家池从 2.7 GiB 挤到 0.5 GiB，SSD 专家增加 1694 个。每次 decode 都要从 SSD 读更多专家权重 → 速度腰斩。

## 8.4 结论与建议

| 需求 | 推荐配置 | 预期速度 |
|------|---------|---------|
| 日常对话 / Agent（速度优先） | **256K** | 110-162 tok/s |
| 长文档分析（偶尔用） | 512K | 39-74 tok/s |
| 想两全其美 | 需要 ≥24GB RAM 或更大显存 | — |

**本次选择 256K 作为默认配置**：
- 满足"至少 256K"的需求
- 速度是 512K 的 2-3 倍
- 512K 保留为可选配置，长文档场景手动切换

切换命令（512K）：

```bash
bin/basalt.exe serve models/Qwen4-35B-A3B-NVFP4.basalt \
  --python <python3.12> \
  --max-context 524288 \
  --kv int8 --kv-resident 20480 --ple-io direct --port 8080
```

## 8.5 关于 512K 的补充说明

Basalt 官方支持最高 **1,048,576**（1M）上下文。理论上本机也能启动：

```bash
--max-context 1048576
```

但按本机实测趋势推算，1M 配置下 KV 会吃掉更多显存，RAM 专家池将完全归零，**速度可能降到 20-40 tok/s**，实际可用性很低。

**如果你确实需要 512K 或 1M 做长文档分析**，建议：
1. 关闭所有其他占内存的程序（Chrome、IDE 等），争取 20GB+ 可用 RAM
2. 用 `--kv nvfp4` 代替 `int8`（KV 更省，但要接受轻微质量损失）
3. 接受冷启动更慢，用的时候耐心等缓存预热

---

**数据文件**：`results/context_256k.txt`、`results/context_512k.txt`
