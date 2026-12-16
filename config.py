"""
ZM Server - A股涨停关联分析智能系统
全局配置
"""
import os
from pathlib import Path

# ===== 项目路径 =====
PROJECT_ROOT = Path(__file__).parent
DATA_DIR = PROJECT_ROOT / "data_store"
DB_PATH = DATA_DIR / "limit_up.duckdb"
VECTOR_DB_PATH = DATA_DIR / "chroma_db"
MODEL_DIR = PROJECT_ROOT / "models"
TRAIN_DATA_DIR = PROJECT_ROOT / "train_data"
LOG_DIR = PROJECT_ROOT / "logs"

# 自动创建必要目录
for _dir in [DATA_DIR, MODEL_DIR, TRAIN_DATA_DIR, LOG_DIR, VECTOR_DB_PATH]:
    _dir.mkdir(parents=True, exist_ok=True)


def _load_dotenv(path):
    """极简 .env 读取(无第三方依赖): 已存在的环境变量不覆盖。"""
    try:
        for ln in Path(path).read_text(encoding='utf-8').splitlines():
            ln = ln.strip()
            if not ln or ln.startswith('#') or '=' not in ln:
                continue
            k, v = ln.split('=', 1)
            os.environ.setdefault(k.strip(), v.strip())
    except FileNotFoundError:
        pass


_load_dotenv(PROJECT_ROOT / '.env')

# ===== 数据源配置 =====
TUSHARE_TOKEN = os.getenv("TUSHARE_TOKEN", "")
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
DASHSCOPE_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

# ===== 数据采集配置 =====
DATA_START_DATE = "20200101"  # 历史数据起始日期
REQUEST_INTERVAL = 0.3  # API请求间隔(秒)
MAX_RETRIES = 3
RETRY_DELAY = 2

# ===== 数据库表名 =====
TABLE_LIMIT_UP = "limit_up_pool"
TABLE_BROKEN = "broken_board"
TABLE_STOCK_INFO = "stock_info"
TABLE_PATTERN = "patterns"
TABLE_SIGNAL = "daily_signals"
TABLE_CORRELATION = "daily_correlation"

# ===== 关联分析配置 =====
ANALYSIS_CONFIG = {
    "broken_lookback_days": 5,      # 断板股回溯天数
    "min_co_occurrence": 3,         # 最小共现次数
    "concept_min_stocks": 2,        # 概念板块涨停数阈值(板块效应)
    "high_board_threshold": 8,      # 高位妖股定义: 连板数>=8
    "history_sample_days": 250,     # 历史回看交易日数
    "min_lift": 2.0,                # 最小提升度(过滤伪关联)
}

# ===== 模式库配置 =====
PATTERN_CONFIG = {
    "auto_discover_enabled": True,
    "min_sample_for_discovery": 3,   # 自动发现最少样本数
    "min_confidence": 0.6,           # 最低置信度
    "max_patterns": 500,             # 模式库最大容量
    "pending_review_days": 7,        # 待审核模式过期天数
}

# ===== RAG配置 =====
RAG_CONFIG = {
    "embedding_model": "BAAI/bge-large-zh-v1.5",
    "embedding_dim": 1024,
    "reranker_model": "BAAI/bge-reranker-large",
    "top_k": 10,
    "rerank_top_k": 5,
    "collections": {
        "daily_correlations": "每日关联分析结果",
        "patterns": "关联模式库",
        "high_board_cases": "高位连板案例",
        "stock_profiles": "个股属性画像",
        "daily_signals": "每日信号",
    }
}

# ===== LLM配置 =====
LLM_CONFIG = {
    # 推理方式: "dashscope"(百炼API) 或 "local"(本地/EAS部署)
    "backend": os.getenv("LLM_BACKEND", "dashscope"),
    # 百炼API配置
    "dashscope_model": "qwen-plus",
    # 本地/EAS配置
    "local_model_path": str(MODEL_DIR / "qwen2.5-14b-lora"),
    "local_base_url": os.getenv("LLM_BASE_URL", "http://localhost:8001/v1"),
    # 生成参数
    "temperature": 0.7,
    "top_p": 0.9,
    "max_tokens": 2048,
}

# ===== 训练配置 =====
TRAIN_CONFIG = {
    "base_model": "Qwen/Qwen2.5-14B-Instruct",
    "lora_rank": 64,
    "lora_alpha": 128,
    "lora_dropout": 0.05,
    "learning_rate": 2e-4,
    "num_epochs": 3,
    "batch_size": 4,
    "gradient_accumulation_steps": 8,
    "max_seq_length": 2048,
    "warmup_ratio": 0.03,
    "lora_target_modules": [
        "q_proj", "k_proj", "v_proj", "o_proj",
        "gate_proj", "up_proj", "down_proj"
    ],
    "output_dir": str(MODEL_DIR / "lora_output"),
}

# ===== 服务配置 =====
SERVE_CONFIG = {
    "host": "0.0.0.0",
    "port": 8000,
    "api_prefix": "/api/v1",
    "api_token": os.getenv("API_TOKEN", ""),  # 可选的API访问token
}

# ===== 定时任务配置 =====
SCHEDULE_CONFIG = {
    "daily_update_cron": "0 16 * * 1-5",  # 周一到周五16:00
    "backup_cron": "0 2 * * *",            # 每天凌晨2:00备份
    "timezone": "Asia/Shanghai",
}

# ===== 日志配置 =====
LOG_CONFIG = {
    "level": "INFO",
    "rotation": "10 MB",
    "retention": "30 days",
    "log_file": str(LOG_DIR / "zmserver.log"),
}
