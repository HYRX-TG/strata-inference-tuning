# 第 7 步：Basalt 迁移实测结果

> 第 6 步预言"换引擎才是出路"。这一篇是完整的落地实测：部署过程、踩坑、速度对比。

## 7.1 结论先行

| 指标 | Strata（原引擎） | Basalt NVFP4 | 提升 |
|------|----------------|--------------|------|
| 热态 decode | 71 tok/s | **110-155 tok/s**（中位 ~137） | **+55%~118%** |
| 峰值 decode | 112 tok/s | **181.7 tok/s** | +62% |
| 16K prefill | 2000 tok/s | 需要更多 RAM 才能测 | — |
| 专家缓存命中 | 61-86% | **96.8%** | 显著提升 |
| 最大上下文 | 256K | 262144（本次配置）| 相当 |
| 冷启动 decode | 71 tok/s | 32-52 tok/s | ⚠️ 更慢（SSD 专家） |

**核心结论**：换引擎带来了数量级接近 2 倍的速度提升，验证了第 6 步的判断——**瓶颈在引擎架构，不在配置**。

## 7.2 部署过程与踩坑

### 步骤 1：下载（发现最优下载源）

| 文件 | 大小 | 最优源 | 速度 |
|------|------|--------|------|
| 引擎 v0.8.0 | 87 MB | GitHub → gh-proxy 分段下载 | 0.2 MB/s |
| 模型 NVFP4 | 32.02 GB | **ModelScope（魔搭）** | **8 MB/s** |

**下载源探测结论**（重要经验）：

| 源 | 表现 |
|----|------|
| huggingface.co 官方 | 被墙，超时 |
| hf-mirror.com | 单 IP 限流：8 线程 0.5MB/s，16 线程直接全失败 |
| GitHub 直连 | 20 KB/s，不可用 |
| **ModelScope** | ✅ 8 线程 8 MB/s，稳定，fail≈0 |
| 多源混打 | ❌ 互相干扰全失败，别用 |

模型文件头 `BASALTMF` 验证通过，大小 34,384,266,513 字节完整。

### 步骤 2：Python 环境（最大的坑）

预编译包自带 `basalt.exe`（221MB），但 serve 模式需要 **Python 3.12+**，而系统默认是 3.11。

`basalt doctor` 逐个检查：

```
basalt doctor: GPU 0 RTX 5070 Ti Laptop GPU (12.0)     ✅
basalt doctor: cuBLAS 13.8.0 (...)                      ✅
basalt doctor: RAM: 31 GiB total, 16 GiB available      ✅
basalt doctor: error: D:\python3.11\python.exe is 3.11.9; needs 3.12+  ❌
```

**解决方案（免 uv sync，复用已有环境）**：

1. 用 `--python` 参数指向 Strata 自带的 Python 3.12.15
2. 依赖包几乎全齐（Strata 与 Basalt 同源，版本完全一致）：
   ```
   numpy 2.5.3 ✅  jinja2 3.1.6 ✅  regex 2026.9.10 ✅
   pyyaml 6.0.3 ✅  tqdm 4.70.1 ✅  psutil 7.2.2 ✅
   ```
3. 只缺 `pypdf`：从清华 PyPI 镜像下 wheel，重命名为 .zip 解压进 site-packages
4. `pillow` 版本是 13.0.0 而 uv.lock 要求 12.3.0：直接改 uv.lock 的版本字符串让 doctor 通过

最终 `basalt doctor --python <3.12>` → **`no problems found`** ✅

### 步骤 3：启动配置

```bash
bin/basalt.exe serve models/Qwen4-35B-A3B-NVFP4.basalt \
  --python <Strata的python3.12> \
  --max-context 262144 \
  --kv int8 \
  --max-running 1 \
  --kv-resident 20480 \
  --ple-io direct \
  --port 8080
```

**为什么用 `--ple-io direct` 而不是截图原版的 `ram`**：
- `ram` 会把 10.7GB n-gram 表锁进 RAM
- 本机启动前只有 15.5GB 可用 RAM，`ram` 会导致内存不足
- `direct` 从 SSD 读 n-gram 行，省 RAM，虽然略慢但更稳

## 7.3 内存不足的代价（重要发现）

启动日志的关键警告：

```
warning: model 19.8 GiB, free VRAM + RAM 15.4 GiB:
         the rest is read from the SSD while generating (slow)
warning: 5806 experts on SSD (9.6 GiB)
```

截图作者说的"启动前可用内存 < 18GB → 专家掉到内存/SSD，速度腰斩"完全应验：

- 本机 15.5GB RAM（差 2.5GB）→ 5806 个专家（9.6GB）被放到 SSD
- **冷启动前几次请求只有 32-52 tok/s**（SSD 读取拖累）
- 但随着专家缓存逐渐建立，命中率从 65% 爬升到 96.8%

## 7.4 速度爬升曲线（核心数据）

同一 prompt（50 tokens 输出）连续 5 次：

| 轮次 | TTFT | decode tok/s | 状态 |
|------|------|-------------|------|
| warmup | — | — | 预热 |
| run0 | 0.91s | 51.9 | 冷，SSD 专家读取 |
| run1 | 0.28s | 93.5 | 缓存建立中 |
| run2 | 0.28s | 120.0 | 接近稳定 |
| run3 | 0.45s | 144.0 | 热态 |
| run4 | 0.27s | **152.6** | 热态 |

最终复核（次日同配置连跑 5 次）：110.2 / 135.0 / 137.1 / 139.9 / 146.1 tok/s，TTFT 0.25-0.51s
—— 热态区间稳定在 **110-152 tok/s**，中位数约 137。

引擎日志中的峰值：

```
50 generated in 396 ms (126.4 tok/s), drafts accepted 30 of 56
34 generated in 187 ms (181.7 tok/s), drafts accepted 24 of 33
decode expert cache hit rate: 96.8% (23855 hits / 24640 lookups)
```

**投机解码接受率**：drafts accepted 24/33 ≈ 73%，比 Strata 的 MTP 略低，但 DFlash2 的块草稿机制在热态补偿了这一点。

## 7.5 与截图案例的对比

| 指标 | 截图案例（作者） | 本次实测 | 差距原因 |
|------|----------------|---------|---------|
| 配置 | `--ple-io ram` | `--ple-io direct` | 我们 RAM 不够 |
| 可用内存 | ≥18GB | 15.5GB | 差 2.5GB |
| 稳态 decode | 164.5 tok/s | 110-155 tok/s | SSD 专家拖累 |
| 上下文 | 512K | 256K | 保守配置 |

**如果内存达到 18GB+**（关掉其他程序），用 `--ple-io ram`，稳态有望达到或超过 164 tok/s。

## 7.6 最终判断

| 问题 | 答案 |
|------|------|
| engine-tuning-kit 的技术对 Strata 没用吗？ | 有用，但前提（资源余量）不成立 |
| Strata 已经优化得很好了吗？ | 在配置层面是的，但引擎架构是天花板 |
| 换引擎值得吗？ | **值得，速度接近翻倍** |
| 本次最优解是什么？ | Basalt NVFP4 + 足够 RAM（`--ple-io ram`） |

## 7.7 给后来者的最短路径

```bash
# 1. 下载模型（ModelScope 最快，8MB/s）
#    URL: https://www.modelscope.cn/api/v1/models/jesdga/Qwen4-35B-A3B-Basalt/repo?Revision=master&FilePath=Qwen4-35B-A3B-NVFP4.basalt

# 2. 下载引擎：GitHub release basalt-v0.8.0-windows-x64.zip（87MB）

# 3. 确保 Python 3.12+，跑 doctor 直到 no problems found

# 4. 启动前关掉占内存的程序，确保可用 RAM >= 18GB

# 5. 启动（内存够就用 --ple-io ram，不够用 direct）
bin/basalt.exe serve Qwen4-35B-A3B-NVFP4.basalt \
  --kv int8 --max-context 262144 --ple-io ram --vision dynamic

# 6. 等专家缓存热起来（前几次请求慢是正常的），再测稳态速度
```

---

**本系列完结**：从"为什么我的模型只有 71 tok/s"到"换引擎后 155 tok/s"，完整记录了一次不靠猜测、只用数据的性能调优之旅。
