# 开发指南

## 1. 开发环境搭建

### 1.1 Python环境

本项目需要 **Python 3.11 或 3.12**（不支持3.14，torch等库尚未适配）。

```bash
# 1. 下载安装 Python 3.11
#    https://www.python.org/downloads/release/python-3119/

# 2. 在项目目录创建虚拟环境
cd D:\workspace\zmServer
C:\Python311\python.exe -m venv .venv

# 3. 激活虚拟环境
.venv\Scripts\activate

# 4. 升级pip
python -m pip install --upgrade pip

# 5. 安装依赖
pip install -r requirements.txt
```

### 1.2 PyCharm配置

1. 用PyCharm打开 `D:\workspace\zmServer` 作为项目
2. Settings → Project → Python Interpreter → 选择 `.venv\Scripts\python.exe`
3. Settings → Editor → File Encodings → 全部设为 UTF-8
4. 标记 `src` 目录为 Sources Root（右键 → Mark Directory as → Sources Root）

### 1.3 数据源账号

#### tushare（推荐，历史数据最全）

1. 注册: https://tushare.pro/register
2. 获取token后充值20元（获得200积分，够用）
3. 配置环境变量:
   ```
   Windows: 系统环境变量新增 TUSHARE_TOKEN = your_token
   Linux: export TUSHARE_TOKEN=your_token
   ```

#### akshare（免费备用）

- 无需注册，直接 `pip install akshare` 即可
- 限制：部分接口不支持历史日期查询

### 1.4 Git配置

```bash
cd D:\workspace\zmServer
git init
git add .
git commit -m "init: 项目初始化"

# 关联远程仓库（Gitee推荐，国内速度快）
git remote add origin https://gitee.com/your-name/zmServer.git
git push -u origin master
```

---

## 2. 开发规范

### 2.1 代码风格

- 遵循 PEP 8
- 类型注解：所有公开函数必须有类型注解
- 文档字符串：所有类和公开方法必须有docstring
- 日志：使用 loguru，不用 print

### 2.2 项目约定

```python
# 文件头模板
"""
模块说明
"""
from __future__ import annotations

# 导入顺序: 标准库 → 第三方 → 本地
import os
import pandas as pd
from src.data.db import DatabaseManager

# 常量全大写
MAX_RETRIES = 3

# 类名PascalCase
class PatternMatcher:
    """模式匹配引擎"""
    
    def __init__(self, db: DatabaseManager):
        self.db = db
    
    # 方法名snake_case
    def match_all(self, date: str) -> list[Signal]:
        """匹配指定日期的所有活跃模式"""
        ...
```

### 2.3 数据约定

- 股票代码统一格式: `002559.SZ` / `603960.SH` / `835174.BJ`
- 日期统一格式: `2024-03-05`（ISO格式）
- 金额单位: 万元（封单金额）、亿元（市值）
- 首字母: 大写，如 `KL`、`ZJ`

---

## 3. 模块开发顺序

### Phase 1: 数据层（第1-2周）

**目标**: 把2021年至今的涨停数据完整入库

开发顺序:
1. `src/data/db.py` — 数据库初始化和基础CRUD
2. `src/data/collector.py` — tushare/akshare数据采集
3. `src/data/stock_info.py` — 个股属性采集（首字母计算）
4. `src/data/concept.py` — 概念板块映射
5. `scripts/init_db.py` — 初始化脚本
6. `scripts/fetch_history.py` — 全量历史拉取脚本

验证标准:
```python
# 跑通后检查
db = DatabaseManager()
df = db.query_limit_up(date="2024-03-05")
assert len(df) > 0  # 应该有数据
assert "initials" in df.columns  # 应该有首字母字段
```

### Phase 2: 分析层（第3周）

**目标**: 实现关联分析算法

开发顺序:
1. `src/analysis/feature.py` — 特征提取
2. `src/analysis/correlation.py` — 关联挖掘
3. `src/analysis/backtrack.py` — 高位连板回溯

验证标准:
```python
engine = CorrelationEngine(db)
results = engine.broken_to_limit_correlation("2024-03-05", lookback_days=5)
# 应该能找到断板股与当日涨停股的关联
```

### Phase 3: 模式层（第4周）

**目标**: 模式库完整功能

开发顺序:
1. `src/pattern/model.py` — 数据结构定义
2. `src/pattern/miner.py` — 自动模式挖掘
3. `src/pattern/matcher.py` — 每日匹配引擎
4. `src/pattern/user_input.py` — 用户录入解析

### Phase 4: RAG + 训练（第5-6周）

开发顺序:
1. `src/rag/vector_store.py` — Chroma向量库
2. `src/rag/embeddings.py` — bge嵌入
3. `src/rag/retriever.py` — 检索器
4. `src/train/dataset.py` — QA对构造
5. `src/train/finetune.py` — LoRA微调（在PAI-DSW上跑）

### Phase 5: 服务层（第7周）

开发顺序:
1. `src/serve/prompts.py` — Prompt模板
2. `src/serve/chat.py` — 对话编排
3. `src/serve/app.py` — FastAPI应用
4. `src/serve/scheduler.py` — 定时任务

---

## 4. 本地调试技巧

### 4.1 数据采集调试

```python
# 先用少量数据测试，不要一上来就拉全量
import tushare as ts
pro = ts.pro_api(os.getenv("TUSHARE_TOKEN"))

# 测试拉取一天
df = pro.limit_list_d(trade_date="20240305", limit_type="U")
print(df.head())
print(df.columns.tolist())
```

### 4.2 分析逻辑调试

```python
# 用Jupyter Notebook交互式调试
# PyCharm中: Tools → Python Scientific → 打开Notebook
# 或者: jupyter notebook

# 好处: 可以逐步执行，看中间变量
```

### 4.3 LLM调用调试（不部署本地模型）

开发阶段可以直接调用阿里云百炼API测试对话效果：

```python
import openai

client = openai.OpenAI(
    api_key="your-dashscope-key",
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
)

response = client.chat.completions.create(
    model="qwen-plus",
    messages=[{"role": "user", "content": "分析一下克来机电"}]
)
```

---

## 5. 测试策略

### 5.1 单元测试

```bash
# tests/ 目录下
pytest tests/ -v
```

重点测试:
- 首字母计算是否正确
- 关联分析算法输出格式
- 模式匹配逻辑

### 5.2 集成测试

- 端到端: 数据采集 → 分析 → 匹配 → 信号输出
- 用固定的历史日期做回归测试

### 5.3 效果评估

- 模式发现的质量: 人工审核前20个自动发现的模式
- 对话回答的质量: 准备20个标准问题，对比回答

---

## 6. 常见问题

### Q: akshare接口报错/数据为空？

A: akshare依赖东方财富网页接口，可能因页面改版失效。解决方案：
1. 升级akshare到最新版: `pip install akshare --upgrade`
2. 切换tushare作为主数据源
3. 加入重试和异常处理

### Q: tushare积分不够？

A: 200积分可以调用 `limit_list_d` 接口。如果不够：
1. 充值（20元=200积分）
2. 或用akshare的当日接口每天定时采集（攒数据）

### Q: 本地跑不动embedding模型？

A: bge-large-zh在CPU上也能跑，只是慢。开发阶段可以：
1. 用小模型 `bge-small-zh` 代替
2. 或直接用百炼API的embedding接口

### Q: Python 3.14装不上torch？

A: 目前torch不支持3.14。必须用3.11或3.12。建议单独安装一个Python 3.11。
