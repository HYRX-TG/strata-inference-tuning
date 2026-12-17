# 第 2 步：建立性能基线

> 没有基线，就没有"优化"。这一阶段用引擎官方基准工具建立可信、可复现的性能数据。

## 2.1 为什么用官方基准工具

自己写计时器看似简单，但容易踩坑：

- 流式响应的首 token 延迟难以准确捕获
- prefill 与 decode 阶段混杂，无法分离
- 缓存命中、多轮对话等真实场景覆盖不到

Strata 自带的 `strata_bench.py` 覆盖了 4 类典型负载，且已做预热（warm-up），结果更可信。

## 2.2 运行基准测试

```bash
python tools/strata_bench.py --url http://127.0.0.1:8080
```

测试套件构成：

1. **chat**：3 个短问题 × 3 轮，每个生成 100 tokens
2. **4K prompt**：3 个 ~4096 token 的新鲜 prompt，各生成 24 tokens
3. **16K prompt**：3 个 ~16384 token 的新鲜 prompt
4. **agent**：6 轮对话 + 工具调用，模拟真实 Agent 场景

完整运行约 3-10 分钟。原始输出见 [`results/baseline_bench.txt`](../results/baseline_bench.txt)。

## 2.3 基线结果

### 核心指标（3 轮中位数）

| 场景 | 指标 | 中位数 | 波动范围 |
|------|------|--------|---------|
| 短对话 | decode tok/s | **71.0** | 66.1 – 76.2 |
| 短对话 | TTFT | **0.43 s** | 0.41 – 40.81* |
| 4K prompt | prefill tok/s | **1750.6** | 1745.2 – 1777.0 |
| 4K prompt | TTFT | **2.32 s** | 2.30 – 2.34 |
| 16K prompt | prefill tok/s | **1999.8** | 1983.2 – 2002.4 |
| 16K prompt | TTFT | **8.06 s** | 8.05 – 8.13 |
| Agent 多轮 | decode tok/s | **106.9** | 74.1 – 115.2 |
| Agent 多轮 | 缓存命中率 | **70.74%** | — |
| Agent 多轮 | 每会话重读 tokens | **5.0** | — |

> \* 短对话 TTFT 有一个 40.81s 的异常值，是测试开始时模型首次加载/PLE 表预热导致，属冷启动，非稳态。

### 值得注意的现象

**1. Agent 场景比短对话更快（106.9 vs 71.0 tok/s）**

原因：多轮对话中大量 token 命中了会话缓存（70.74%），实际每轮只需重读约 5 个 token，prefill 压力骤降。

**2. 16K prefill 反而比 4K 快（1999.8 vs 1750.6 tok/s）**

原因：更长的 prompt 能更充分地利用 GPU 并行度，摊薄 kernel launch 开销。这说明引擎的 prefill 管线设计良好。

**3. 投机解码接受率极高**

日志中 MTP 草稿接受率普遍在 78-93%：

```
drafts accepted 103 of 110   (93.6%)
drafts accepted 85 of 100    (85.0%)
```

这是 decode 速度的主要贡献者。

## 2.4 显存与内存画像

| 资源 | 总量 | 占用 | 剩余 |
|------|------|------|------|
| 显存 | 12 GB | ~11.3 GB | ~1.1 GB ⚠️ |
| 系统内存 | 31.2 GB | ~30 GB | ~0.7-3 GB ⚠️ |

引擎日志中的警告：

```
1001 MiB of the card's memory are free at the start of this request.
Below 1024 MiB Windows can move GPU memory to system RAM,
and decode can then fall to a few tokens a second.
```

**这是一颗定时炸弹**：显存已经贴着 1024 MiB 的警戒线，一旦触发 Windows WDDM 页面置换，decode 会从 100+ tok/s 暴跌到个位数。

## 2.5 基线结论

```
┌─────────────────────────────────────────────┐
│ 基线画像                                     │
│                                             │
│ decode:   71 tok/s (短) / 107 tok/s (agent) │
│ prefill:  1750-2000 tok/s                   │
│ TTFT:     0.43s (短) / 8s (16K)             │
│ 接受率:   78-93%                            │
│ 缓存命中: 70.74%                            │
│                                             │
│ 状态: 性能良好，但资源贴着极限运行            │
│ 风险: 显存 < 1.1GB，随时可能触发页面置换      │
└─────────────────────────────────────────────┘
```

这个基线画像设定了优化目标：

- **提升 decode**：在投机解码上做文章
- **稳定显存**：避免页面置换导致的速度暴跌
- **降低 TTFT**：利用会话缓存减少重复 prefill

下一步将针对这三个目标提出假设并逐一验证。

---

**下一步**：[提出优化假设](03-optimization-hypotheses.md)
