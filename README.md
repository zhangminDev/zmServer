# ZM Server - A股涨停关联分析智能系统

## 项目简介

基于开源大模型构建的A股涨停数据关联分析系统，能够自动挖掘涨停股之间的属性关联模式（首字母、名字关键字、地域、概念板块等），结合历史高位连板案例建模，提供实时涨停指引和自然语言对话交互能力。

## 核心能力

1. **历史数据采集** - 拉取2021年至今A股所有涨停/断板/炸板数据
2. **关联模式挖掘** - 自动发现涨停股属性间的统计学关联关系
3. **高位连板建模** - 针对8连板以上历史级妖股做专项深度建模
4. **用户自定义模式** - 支持用户输入语料定义关联规则（如"X经常输C"）
5. **实时指引推送** - 每日收盘后匹配模式库，输出操作指引信号
6. **自然语言对话** - 问个股预期，给出逻辑链推理和概率依据

## 技术架构

```
[数据采集层] → [关联分析引擎] → [模式库 Pattern DB] → [向量知识库 RAG]
                                         ↑                      ↓
                                [用户录入模式]          [LLM推理 Qwen2.5-14B]
                                                               ↓
                                                    [对话服务 FastAPI]
```

## 技术栈

| 层次 | 技术选型 |
|------|----------|
| 数据源 | akshare / tushare Pro |
| 存储 | DuckDB (结构化) + Chroma (向量) |
| 分析 | pandas + 自研关联挖掘算法 |
| 嵌入模型 | BAAI/bge-large-zh-v1.5 |
| 基座LLM | Qwen2.5-14B-Instruct |
| 微调 | LoRA (PEFT / LLaMA-Factory) |
| 推理 | vLLM / 阿里云百炼API |
| 服务 | FastAPI + uvicorn |
| 部署 | 阿里云 ECS + PAI-DSW/EAS |

## 项目结构

```
zmServer/
├── docs/                    # 项目文档
│   ├── PRD.md              # 产品需求文档
│   ├── design.md           # 系统设计文档
│   ├── development.md      # 开发指南
│   └── deployment.md       # 部署文档
├── src/                     # 源代码
│   ├── data/               # 数据采集模块
│   │   ├── collector.py    # 涨停数据采集器
│   │   ├── stock_info.py   # 个股属性采集
│   │   ├── concept.py      # 概念板块映射
│   │   └── db.py           # 数据库操作封装
│   ├── analysis/           # 关联分析模块
│   │   ├── correlation.py  # 关联关系挖掘
│   │   ├── feature.py      # 特征工程
│   │   └── backtrack.py    # 高位连板回溯
│   ├── pattern/            # 模式库模块
│   │   ├── model.py        # 模式数据结构
│   │   ├── matcher.py      # 模式匹配引擎
│   │   ├── miner.py        # 自动模式挖掘
│   │   └── user_input.py   # 用户模式录入解析
│   ├── rag/                # RAG检索增强模块
│   │   ├── vector_store.py # 向量库管理
│   │   ├── embeddings.py   # 文本嵌入
│   │   └── retriever.py    # 检索器
│   ├── train/              # 模型训练模块
│   │   ├── dataset.py      # 训练数据构造
│   │   ├── finetune.py     # LoRA微调脚本
│   │   └── evaluate.py     # 模型评估
│   └── serve/              # 服务层
│       ├── app.py          # FastAPI主应用
│       ├── chat.py         # 对话处理逻辑
│       ├── prompts.py      # Prompt模板
│       └── scheduler.py    # 定时任务
├── tests/                   # 单元测试
├── scripts/                 # 运维脚本
│   ├── init_db.py          # 数据库初始化
│   ├── fetch_history.py    # 历史数据全量拉取
│   └── daily_update.py     # 每日增量更新
├── config.py                # 全局配置
├── requirements.txt         # Python依赖
└── README.md                # 本文件
```

## 快速开始

### 环境要求

- Python 3.11 或 3.12（注意：3.14暂不兼容torch等库）
- 内存 >= 8GB
- 磁盘空间 >= 10GB（数据存储）

### 安装

```bash
# 1. 克隆项目
git clone <your-repo-url>
cd zmServer

# 2. 创建虚拟环境
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/Mac
source .venv/bin/activate

# 3. 安装依赖
pip install -r requirements.txt

# 4. 配置tushare token（用于历史数据拉取）
# 注册 https://tushare.pro 获取token
set TUSHARE_TOKEN=your_token_here
```

### 运行

```bash
# 初始化数据库
python scripts/init_db.py

# 拉取历史数据（首次运行，耗时较长）
python scripts/fetch_history.py --start 20210101

# 每日增量更新
python scripts/daily_update.py

# 启动对话服务
python -m src.serve.app
```

## 开发计划

| 阶段 | 内容 | 状态 |
|------|------|------|
| Phase 1 | 数据采集 + 存储 | 待开发 |
| Phase 2 | 关联分析引擎 + 高位连板建模 | 待开发 |
| Phase 3 | 模式库（自动挖掘 + 用户录入） | 待开发 |
| Phase 4 | RAG向量知识库 | 待开发 |
| Phase 5 | LoRA微调训练 | 待开发 |
| Phase 6 | 对话服务 + 部署上线 | 待开发 |

## 免责声明

本项目仅供学习研究使用，所有分析输出不构成任何投资建议。股市有风险，投资需谨慎。
