# 部署文档

## 1. 部署架构

### 1.1 生产环境拓扑

```
                    ┌─────────────────────┐
                    │   用户 (Web/API/微信)  │
                    └──────────┬──────────┘
                               │ HTTPS
                               ▼
                    ┌─────────────────────┐
                    │   阿里云 SLB (可选)    │
                    └──────────┬──────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────┐
│                    ECS (2核4G, Ubuntu 22.04)                │
│                                                            │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────────┐  │
│  │ Nginx (反代)  │  │ FastAPI      │  │ Crontab       │  │
│  │ 端口: 80/443 │→ │ 端口: 8000   │  │ 定时数据采集   │  │
│  └──────────────┘  └──────┬───────┘  └───────────────┘  │
│                            │                               │
│  ┌──────────────┐  ┌──────┴───────┐                       │
│  │ DuckDB       │  │ Chroma       │                       │
│  │ /data/db/    │  │ /data/chroma/│                       │
│  └──────────────┘  └──────────────┘                       │
│                            │                               │
└────────────────────────────┼───────────────────────────────┘
                             │ HTTP (内网)
                             ▼
              ┌──────────────────────────────┐
              │  LLM推理 (二选一)              │
              │  A: PAI-EAS (自部署Qwen2.5)   │
              │  B: 百炼API (按token付费)      │
              └──────────────────────────────┘
```

### 1.2 资源清单

| 资源 | 规格 | 用途 | 月费用 |
|------|------|------|--------|
| ECS | 2核4G, 50GB SSD | 主服务 | ~60-80元 |
| OSS | 标准存储 | 数据备份 | ~5元 |
| 百炼API | 按量 | LLM推理 | ~30元(日50次对话) |
| PAI-DSW | A10 24G | 模型训练(按需) | ~50元/次 |
| PAI-EAS | A10 24G | 自部署推理(可选) | ~2000元/月 |
| 域名+SSL | - | HTTPS访问(可选) | ~50元/年 |

**最低成本方案**: ECS + 百炼API = 约 **100元/月**

---

## 2. ECS服务器部署步骤

### 2.1 购买ECS

1. 登录阿里云控制台 → 云服务器ECS → 创建实例
2. 配置选择:
   - 地域: 华东2(上海) 或 华北2(北京)
   - 实例规格: ecs.t6-c1m2.large (2核4G 突发型)
   - 镜像: Ubuntu 22.04 64位
   - 存储: 50GB ESSD
   - 带宽: 按量付费 或 3Mbps固定
   - 安全组: 开放 22(SSH), 80(HTTP), 443(HTTPS), 8000(API)
3. 设置root密码或SSH密钥

### 2.2 服务器初始化

```bash
# SSH登录
ssh root@your-ecs-ip

# 系统更新
apt update && apt upgrade -y

# 安装基础工具
apt install -y git python3.11 python3.11-venv python3-pip nginx

# 创建项目目录
mkdir -p /opt/zmserver
cd /opt/zmserver

# 克隆代码
git clone https://gitee.com/your-name/zmServer.git .

# 创建虚拟环境
python3.11 -m venv .venv
source .venv/bin/activate

# 安装依赖
pip install -r requirements.txt

# 配置环境变量
cat > .env << EOF
TUSHARE_TOKEN=your_token_here
DASHSCOPE_API_KEY=your_dashscope_key
EOF
```

### 2.3 数据初始化

```bash
# 激活环境
cd /opt/zmserver
source .venv/bin/activate
source .env  # 加载环境变量

# 初始化数据库
python scripts/init_db.py

# 拉取历史数据（首次，耗时约2-4小时）
nohup python scripts/fetch_history.py --start 20210101 > logs/fetch.log 2>&1 &

# 检查进度
tail -f logs/fetch.log
```

### 2.4 配置定时任务

```bash
# 编辑crontab
crontab -e

# 添加以下定时任务:
# 每个交易日16:00自动更新数据并分析
0 16 * * 1-5 cd /opt/zmserver && source .venv/bin/activate && source .env && python scripts/daily_update.py >> logs/daily.log 2>&1

# 每天凌晨2:00备份数据库到OSS
0 2 * * * cd /opt/zmserver && source .venv/bin/activate && python scripts/backup_to_oss.py >> logs/backup.log 2>&1
```

### 2.5 启动FastAPI服务

```bash
# 方式1: 直接启动（测试用）
cd /opt/zmserver
source .venv/bin/activate
source .env
uvicorn src.serve.app:app --host 0.0.0.0 --port 8000

# 方式2: systemd服务（生产用，开机自启+自动重启）
cat > /etc/systemd/system/zmserver.service << EOF
[Unit]
Description=ZM Server - Limit Up Analysis
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/zmserver
Environment="PATH=/opt/zmserver/.venv/bin"
EnvironmentFile=/opt/zmserver/.env
ExecStart=/opt/zmserver/.venv/bin/uvicorn src.serve.app:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

# 启动服务
systemctl daemon-reload
systemctl enable zmserver
systemctl start zmserver

# 检查状态
systemctl status zmserver
journalctl -u zmserver -f  # 查看实时日志
```

### 2.6 配置Nginx反向代理（可选）

```bash
cat > /etc/nginx/sites-available/zmserver << EOF
server {
    listen 80;
    server_name your-domain.com;  # 或直接用IP

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_read_timeout 120s;  # LLM推理可能较慢
    }
}
EOF

ln -s /etc/nginx/sites-available/zmserver /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
```

---

## 3. LLM推理服务部署

### 方案A: 百炼API（推荐，低成本）

无需部署GPU，直接调用阿里云百炼的通义千问API。

```python
# src/serve/llm_client.py
import openai

client = openai.OpenAI(
    api_key=os.getenv("DASHSCOPE_API_KEY"),
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
)

def chat_completion(messages: list, model: str = "qwen-plus") -> str:
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=0.7,
        max_tokens=2048
    )
    return response.choices[0].message.content
```

百炼API获取Key:
1. 登录 https://dashscope.console.aliyun.com/
2. 开通服务 → 创建API Key
3. 计费: qwen-plus 约 0.004元/千token(input) + 0.012元/千token(output)

### 方案B: PAI-EAS自部署（高性能，高成本）

适合训练完自有LoRA模型后部署。

```bash
# 1. 在PAI控制台创建EAS服务
# 2. 选择自定义镜像部署
# 3. Dockerfile:
FROM registry.cn-shanghai.aliyuncs.com/pai-dl/pytorch-training:2.1-gpu-py310

RUN pip install vllm transformers

# 模型从OSS挂载或ModelScope下载
CMD ["python", "-m", "vllm.entrypoints.openai.api_server", \
     "--model", "Qwen/Qwen2.5-14B-Instruct-GPTQ-Int4", \
     "--served-model-name", "qwen14b", \
     "--max-model-len", "4096", \
     "--port", "8000"]
```

部署后获得一个内网endpoint，ECS上的FastAPI直接HTTP调用。

---

## 4. PAI-DSW模型训练部署

### 4.1 创建DSW实例

1. PAI控制台 → 交互式建模(DSW) → 创建实例
2. 配置:
   - 镜像: pytorch-2.1-gpu-py310-cu121
   - GPU: A10 24G（或V100 32G）
   - 存储: 挂载OSS或NAS

### 4.2 训练流程

```bash
# 在DSW的Terminal中执行

# 1. 克隆代码
git clone https://gitee.com/your-name/zmServer.git
cd zmServer

# 2. 安装训练框架 (LLaMA-Factory)
git clone https://github.com/hiyouga/LLaMA-Factory.git
cd LLaMA-Factory
pip install -e ".[torch,metrics]"

# 3. 准备训练数据
# 将 src/train/dataset.py 生成的JSON数据放到 LLaMA-Factory/data/ 目录

# 4. 启动训练（WebUI方式）
llamafactory-cli webui
# 浏览器打开 http://localhost:7860
# 选择模型: Qwen2.5-14B-Instruct
# 选择数据集: 你的涨停分析QA数据
# 设置LoRA参数: rank=64, alpha=128, lr=2e-4
# 点击开始训练

# 5. 训练完成后导出模型
# LoRA权重保存在 outputs/ 目录
# 合并导出:
llamafactory-cli export \
    --model_name_or_path Qwen/Qwen2.5-14B-Instruct \
    --adapter_name_or_path outputs/qwen14b-lora \
    --export_dir /opt/merged-model \
    --export_size 4

# 6. 上传到OSS
# ossutil cp -r /opt/merged-model oss://your-bucket/models/qwen14b-zmserver/
```

### 4.3 训练时间和费用

| GPU | 数据量 | LoRA训练时间 | 费用 |
|-----|--------|-------------|------|
| A10 24G | 5000条 | 2-3小时 | ~30元 |
| A10 24G | 10000条 | 4-6小时 | ~60元 |
| V100 32G | 10000条 | 2-3小时 | ~60元 |

**训练完成后立即停止DSW实例，避免持续计费。**

---

## 5. 运维管理

### 5.1 日志查看

```bash
# FastAPI服务日志
journalctl -u zmserver -f

# 定时任务日志
tail -f /opt/zmserver/logs/daily.log

# 数据采集日志
tail -f /opt/zmserver/logs/fetch.log
```

### 5.2 数据备份

```bash
# 手动备份DuckDB到OSS
ossutil cp /opt/zmserver/data_store/limit_up.duckdb oss://your-bucket/backup/

# 备份Chroma向量库
tar -czf /tmp/chroma_backup.tar.gz /opt/zmserver/data_store/chroma_db/
ossutil cp /tmp/chroma_backup.tar.gz oss://your-bucket/backup/
```

### 5.3 服务监控

```bash
# 检查服务是否存活
curl http://localhost:8000/health

# 检查磁盘空间
df -h

# 检查内存使用
free -m

# 查看最近信号输出
curl http://localhost:8000/api/v1/signals/today | python -m json.tool
```

### 5.4 更新部署

```bash
cd /opt/zmserver
git pull origin master
source .venv/bin/activate
pip install -r requirements.txt  # 如有新依赖
systemctl restart zmserver
```

---

## 6. 安全配置

### 6.1 安全组规则

| 端口 | 用途 | 来源 |
|------|------|------|
| 22 | SSH | 仅你的IP |
| 80 | HTTP | 0.0.0.0/0 |
| 443 | HTTPS | 0.0.0.0/0 |
| 8000 | API(内部) | 仅127.0.0.1 |

### 6.2 敏感信息

- tushare token、API key 等通过 `.env` 文件管理
- `.env` 文件加入 `.gitignore`，不提交到代码仓库
- 生产环境建议用阿里云KMS管理密钥

### 6.3 API访问控制（可选）

```python
# 简单的token验证
from fastapi import Depends, HTTPException, Header

async def verify_token(authorization: str = Header(...)):
    if authorization != f"Bearer {os.getenv('API_TOKEN')}":
        raise HTTPException(status_code=401, detail="Invalid token")
```

---

## 7. 故障排查

### 服务启动失败

```bash
# 查看详细错误
journalctl -u zmserver --no-pager -n 50

# 手动启动看报错
cd /opt/zmserver && source .venv/bin/activate && source .env
python -c "from src.serve.app import app; print('OK')"
```

### 数据采集失败

```bash
# 检查tushare token是否有效
python -c "
import tushare as ts, os
pro = ts.pro_api(os.getenv('TUSHARE_TOKEN'))
df = pro.limit_list_d(trade_date='20240305', limit_type='U')
print(f'获取{len(df)}条数据')
"

# 检查网络连通性
curl -I https://api.tushare.pro
```

### 磁盘空间不足

```bash
# 查看大文件
du -sh /opt/zmserver/data_store/*

# 清理日志
find /opt/zmserver/logs -name "*.log" -mtime +30 -delete
```
