# 上云训练手册（AutoDL / 任意 Linux GPU）

目标：把两段式 LoRA SFT 链路在云 GPU 上**真正训练一次**，并用时间隔离回测判定"学延边语料能否跑赢基线"。
本手册面向"突发租卡、几十分钟练完、下卡保存"的模式——**训练不常驻**。

---

## 0. 先选训练策略（二选一）
| 方案 | 配置 | 何时用 |
|---|---|---|
| **★混采单阶段（推荐）** | `mixed_train.yaml` → 从底座训 `ybian_all`（6123 条） | 第一次上云、要省心省显存、避免续训遗忘 |
| 两段式顺序续训 | `stage1_train.yaml` → `stage2_train.yaml` | 想验证"复现打底是否更稳"时再对比 |

以下按**混采单阶段**为主线，两段式差异处会标注。

---

## 1. 租卡
- **平台**：AutoDL（最省，按小时计费，关机不计费）。阿里云备选：gn7i(A10 24G)/gn7e(A100 40G)。
- **规格**：
  - `Qwen2.5-7B` **LoRA bf16**：A10 24G 勉强、**A100 40G 稳**。
  - A10 24G 若想跑：在 yaml 加 `quantization_bit: 4`（QLoRA），或 `cutoff_len: 2048`。
- **镜像**：选 PyTorch ≥ 2.1 + CUDA 12.1 的官方基础镜像（自带 conda）。
- 费用参考：A100 约 3~4 元/时，一次训练 < 1 小时，几十次重训才花完 100~200 元。

---

## 2. 装 LLaMA-Factory
```bash
cd /root
git clone https://github.com/hiyouga/LLaMA-Factory.git
cd LLaMA-Factory
pip install -U "llamafactory[torch,metrics]"
# 国内加速可选 pip -i https://pypi.tuna.tsinghua.edu.cn/simple
```
验证：`llamafactory-cli version`

---

## 3. 下底座模型 Qwen2.5-7B-Instruct
```bash
# 国内用 ModelScope 最稳
pip install modelscope
python -c "from modelscope import snapshot_download; \
snapshot_download('Qwen/Qwen2.5-7B-Instruct', cache_dir='/root/models')"
```
若用 HuggingFace：先 `export HF_ENDPOINT=https://hf-mirror.com`。
记下路径，如 `/root/models/Qwen/Qwen2.5-7B-Instruct`，训练 yaml 里 `model_name_or_path` 填它（或保持 `Qwen/Qwen2.5-7B-Instruct` 让框架自动下）。

---

## 4. 上传数据（本地做，云上收）
**本地**（Windows，git-bash 或 WSL）：
```bash
cd D:/workspace/zmServer
bash scripts/pack_for_train.sh          # 产出 dist/zm_train_<stamp>.tar.gz
```
> 若报缺 `sft_all.jsonl` 等：先本地跑 `python scripts/build_sft_dataset.py --augment --neg-per-day 2` 生成。

**传到训练机**（AutoDL 给了 ssh 指令，形如 `ssh -p 12345 root@region-x.autodl.com`）：
```bash
scp -P <端口> dist/zm_train_<stamp>.tar.gz root@<实例主机>:/root/
```
**训练机解包并铺数据**：
```bash
cd /root && tar xzf zm_train_<stamp>.tar.gz && cd zm_train_<stamp>
# 把数据集 + dataset_info 放进 LLaMA-Factory 的 data 目录
cp sft/*.jsonl sft/dataset_info.json /root/LLaMA-Factory/data/
# 配置留用（yaml 里 dataset_dir: data 即指这里）
```

---

## 5. 训练
```bash
cd /root/LLaMA-Factory
# 用打包里的配置(把 configs/ 拷来或直接编辑)
cp /root/zm_train_<stamp>/configs/*.yaml .
llamafactory-cli train mixed_train.yaml
```
- 产物 adapter：`saves/ybian/mixed`
- 盯着 **eval_loss**：持续下降后走平/上升即过拟合，`load_best_model_at_end` 会取最优。
- 数据量小，**约 10~30 分钟**跑完 3 epochs。

**两段式**则：
```bash
llamafactory-cli train stage1_train.yaml    # -> saves/ybian/stage1
llamafactory-cli train stage2_train.yaml    # 续训 -> saves/ybian/stage2
```

显存不足排查：`quantization_bit: 4`；`per_device_train_batch_size: 1` 并加大 `gradient_accumulation_steps`；降 `cutoff_len`。

---

## 6. 合并权重（给推理用）
```bash
llamafactory-cli export mixed_train.yaml
# -> models/ybian-qwen2.5-7b-mixed (整权重)
```
两段式：把 stage2 yaml 的 `adapter_name_or_path` 指到 stage1、`export_dir` 设好，再 `llamafactory-cli export stage2_train.yaml`。

---

## 7. 起 OpenAI 兼容推理服务
用 vLLM（快）或 LLaMA-Factory 自带 chat：
```bash
pip install vllm
python -m vllm.entrypoints.openai.api_server \
  --model /root/LLaMA-Factory/models/ybian-qwen2.5-7b-mixed \
  --served-model-name ybian --port 8001 --max-model-len 8192
```
自检：`curl http://localhost:8001/v1/models`

---

## 8. 真回测（判定胜负）★
回测需要**数据库**（渲染 OOS 榜 + 真值）。二选一传上去：
- 直接 scp 整库：`scp -P <端口> D:/workspace/zmServer/data_store/limit_up.duckdb root@<实例>:/root/zm/data_store/`
- 或本地 `python scripts/backup_data.py --parquet` 导核心表再传（更小、跨版本）。

在训练机（需有本仓库 scripts/src 代码，`git clone` 你的 GitHub 即可）：
```bash
git clone git@github.com:zhangminDev/zmServer.git /root/zm
cd /root/zm && python -m venv .venv && .venv/bin/pip install duckdb pandas loguru openai
export LLM_BASE_URL=http://localhost:8001/v1
# 关键: 用真模型打 OOS, 对照 mock 基线
.venv/bin/python scripts/backtest_sft.py --backend openai --base-url http://localhost:8001/v1 --model ybian --top 5
```

### 判定门槛
- mock 基线（盘面强度）：**P@N ≈ 0.40 / Recall ≈ 0.74 / 命中日 ≈ 97%**；random 仅 0.07。
- **真模型必须明显 > 0.40 才算语料学到了东西**；若 ≈ 强度基线 → 说明模型只学会了"按强弱排"，语料没增益，回炉调数据/提示词。
- 同时肉眼看 `screener_daily.py` 输出的读盘口吻是否像延边（风格迁移是否成功）。

---

## 9. 收尾：存好、关卡
```bash
# 下载 adapter/合并权重回本地或传 OSS(别只留在实例上, AutoDL 实例数据会随实例释放丢失)
scp -P <端口> -r root@<实例>:/root/LLaMA-Factory/saves/ybian ./adapter_<日期>/
```
- **关机/释放实例**（停止计费）。
- adapter 与 `train_data/weekly/` 数据集快照一起纳入你的异地备份（网盘/OSS）。

---

## 10. 常见坑速查
| 现象 | 原因 / 解决 |
|---|---|
| `dataset xxx not found` | `dataset_info.json` 没和 jsonl 同放 `data/`；或 `dataset` 名不匹配 key |
| 训练秒结束/0 样本 | `dataset_dir` 路径不对（本仓库用相对 `data`）；改绝对路径 |
| `flash_attn` 报错 | 换 `flash_attn: auto` 或 `sdpa`；或装 flash-attn |
| CUDA OOM | `quantization_bit: 4` / batch=1 / 降 cutoff_len |
| 回测连不上模型 | `--base-url` 与 vLLM 端口一致；同机用 `localhost` |
| scp/网络慢 | HuggingFace 走 `HF_ENDPOINT=https://hf-mirror.com`；模型优先 ModelScope |

---
**免责**：本项目仅供个人研究，语料版权归淘股吧及原作者；输出不构成投资建议。
