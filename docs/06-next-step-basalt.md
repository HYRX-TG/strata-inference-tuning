# 第 6 步：真正的出路——换引擎

> 当配置调优触顶，真正的数量级提升来自架构差异。这一篇记录从 Strata 转向 Basalt 的技术依据。

## 6.1 问题的提出

调优过程中看到一个实测案例：同样跑 Qwen4-35B-A3B，别人用另一个引擎达到：

| 指标 | 本项目 Strata | 案例中的引擎 |
|------|--------------|-------------|
| Decode | 71 tok/s | **164.5 tok/s** |
| 16K prefill | 2000 tok/s | **5178 tok/s** |
| 最大上下文 | 256K | **512K** |

差距超过 2 倍，而且对方同样是用 50 系消费卡。这不是配置问题，是引擎架构问题。

## 6.2 Basalt 是什么

**Basalt** 是专为 NVIDIA Blackwell 架构（sm_120，RTX 50 系）设计的本地推理引擎，MIT 许可证，是 Strata 的一个分支。核心差异：

| 维度 | Strata | Basalt |
|------|--------|--------|
| 量化格式 | Q4S + int8 KV | **NVFP4**（4.7 bit/权重） |
| 投机解码 | MTP | **DFlash 2**（7 token 块并行草稿） |
| 专家策略 | GPU 热缓存 + 内存冷专家 | 智能分层，16GB 卡也能跑 |
| 最大上下文 | 256K | **1,048,576** (1M) |
| API 兼容 | OpenAI | OpenAI + Anthropic |

## 6.3 为什么 NVFP4 是关键

Blackwell 架构（RTX 50 系）新增了 **FP4 张量核心**，算力是 FP8 的 2 倍、FP16 的 4 倍。Basalt 的 NVFP4 量化把 35B MoE 模型压缩到 34.4 GB（32 GiB），带来两个收益：

1. **单卡 5090（32GB）可容纳全部专家**：无需 PCIe 交换，命中率 100%
2. **FP4 张量核心满速运行**：prompt 读取的专家矩阵运算直接用 FP4 乘积

对于 12GB 的小卡，放不下的专家仍留在系统内存，但 NVFP4 让"放得下的部分"跑得更快。

## 6.4 DFlash 2 投机解码

不同于 MTP 逐 token 草稿，DFlash 2 **一次生成 7 个 token 的块**，通过 selector 从目标模型 head 的 top-16 候选中选路径：

```
MTP:       draft 1 token → verify → draft 1 token → verify ...
DFlash 2:  draft [t1 t2 t3 t4 t5 t6 t7] → verify all at once
```

在结构化输出场景，DFlash 2 的草稿接受率接近 100%，decode 可达 1060 tok/s（5090 实测）。

## 6.5 官方参考配置

来自 Basalt 官方文档（`docs/models/qwen4-35b-a3b.md`）：

```bash
bin/basalt serve Qwen4-35B-A3B-NVFP4.basalt \
  --kv int8 \
  --max-context 262144 \
  --ple-io ram \
  --vision dynamic
```

关键参数说明：

| 参数 | 作用 | 注意事项 |
|------|------|---------|
| `--kv int8` | KV 缓存 int8 量化 | 推荐；`nvfp4` 更快但质量略降 |
| `--max-context` | 上下文长度 | 默认 8192，最高 1048576 |
| `--ple-io ram` | n-gram 表锁进内存 | ⚠️ 额外占用 ~10.7 GiB RAM |
| `--kv-resident N` | N 个 KV cell 驻留显存 | 其余在 pinned RAM |
| `--vision dynamic` | 按需加载视觉编码器 | 不占常驻显存 |

## 6.6 迁移到 RTX 5070 Ti 12GB 的注意事项

### 内存门槛

截图中的实测案例特别提示：

> 启动前可用内存 < 18GB → 专家掉到内存，速度腰斩。

本机 31GB RAM，若 Strata 未关闭，剩余内存不足。必须先停掉 Strata 再启动 Basalt。

### `--ple-io ram` 的取舍

- 开：n-gram 表读取更快，但锁 10.7 GiB RAM（本机 31GB 勉强够）
- 关（默认 `direct`）：从 SSD 读取，省 RAM，速度略慢但更稳

建议先用 `direct` 起步，稳定后再试 `ram`。

### Python 环境

Basalt 的 serve 部分需要 Python 3.12+。若系统默认是 3.11，可用 `--python` 参数指定已有 3.12 解释器，避免完整 `uv sync`。

## 6.7 预期收益与下一步

基于 16GB 卡的社区数据（Basalt 189 tok/s vs Strata 69.9 tok/s），保守估计本机 12GB + Basalt 可达 **120-180 tok/s**，即 Strata 的 **1.7-2.5 倍**。

完整迁移与实测流程正在进行中，将单独成文。

## 6.8 这一整件事的启示

回到最初的问题——"那些推理优化文档对这个模型不起作用吗？"

**答案**：

1. 优化文档的技术本身是对的，但都有**资源前提**
2. 这台机器的 Strata 引擎已经把配置层面的优化做到了极致
3. 真正的差距在**引擎架构**——新架构（Blackwell FP4 + 专用引擎）带来的是数量级提升，而非百分比提升
4. **选对工具，比调对参数重要得多**

---

## 📚 参考资料

- Basalt 引擎：https://github.com/jesdga95/basalt
- Qwen4-35B-A3B-Basalt 模型：HuggingFace `jesdga/Qwen4-35B-A3B-Basalt`
- SM120 调优配方：HuggingFace `ronburgundyswanson/qwen4-35b-a3b-sm86-sm120-tuning`

---

**这是本系列文档的终点。完整调优之旅：环境探测 → 基线 → 假设 → 实验 → 结论 → 架构升级。**
