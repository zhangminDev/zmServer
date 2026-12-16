# 系统设计文档

## 文档信息

| 项目 | 内容 |
|------|------|
| 产品名称 | ZM Server |
| 版本 | v1.0 |
| 创建日期 | 2026-12-14 |

---

## 1. 系统架构总览

```
┌────────────────────────────────────────────────────────────────────────┐
│                            用户交互层                                    │
│   ┌──────────┐  ┌──────────┐  ┌──────────────┐  ┌──────────────┐     │
│   │ Web对话   │  │ API调用   │  │ 微信/Telegram │  │ 定时推送      │     │
│   └────┬─────┘  └────┬─────┘  └──────┬───────┘  └──────┬───────┘     │
└────────┼──────────────┼───────────────┼─────────────────┼─────────────┘
         │              │               │                 │
         ▼              ▼               ▼                 ▼
┌────────────────────────────────────────────────────────────────────────┐
│                          服务层 (FastAPI)                                │
│   ┌─────────────┐  ┌──────────────┐  ┌─────────────┐                  │
│   │ 对话编排引擎  │  │ 模式匹配服务   │  │ 定时任务调度  │                  │
│   └──────┬──────┘  └──────┬───────┘  └──────┬──────┘                  │
└──────────┼────────────────┼─────────────────┼──────────────────────────┘
           │                │                 │
           ▼                ▼                 ▼
┌────────────────────────────────────────────────────────────────────────┐
│                          智能层                                          │
│   ┌─────────────────┐  ┌─────────────────┐  ┌──────────────────────┐  │
│   │ LLM推理          │  │ RAG检索增强       │  │ 模式库 Pattern DB     │  │
│   │ (Qwen2.5-14B)   │  │ (bge + Chroma)   │  │ (自动挖掘+用户录入)   │  │
│   └────────┬────────┘  └────────┬────────┘  └──────────┬───────────┘  │
└────────────┼────────────────────┼──────────────────────┼──────────────┘
             │                    │                      │
             ▼                    ▼                      ▼
┌────────────────────────────────────────────────────────────────────────┐
│                          分析层                                          │
│   ┌──────────────┐  ┌────────────────┐  ┌──────────────────────────┐  │
│   │ 关联分析引擎   │  │ 高位连板回溯器   │  │ 特征工程（属性提取）       │  │
│   └──────┬───────┘  └──────┬─────────┘  └──────────┬───────────────┘  │
└──────────┼────────────────┼───────────────────────┼───────────────────┘
           │                │                       │
           ▼                ▼                       ▼
┌────────────────────────────────────────────────────────────────────────┐
│                          数据层                                          │
│   ┌──────────────┐  ┌──────────────┐  ┌──────────────┐                │
│   │ DuckDB        │  │ akshare      │  │ tushare Pro   │                │
│   │ (结构化存储)   │  │ (免费数据源)  │  │ (历史数据源)   │                │
│   └──────────────┘  └──────────────┘  └──────────────┘                │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 2. 数据模型设计

### 2.1 涨停池表 (limit_up_pool)

```sql
CREATE TABLE limit_up_pool (
    id              BIGINT PRIMARY KEY,    -- 自增ID
    trade_date      DATE NOT NULL,         -- 交易日期
    stock_code      VARCHAR(10) NOT NULL,  -- 股票代码 (如 002559.SZ)
    stock_name      VARCHAR(50),           -- 股票名称
    board_count     INTEGER,               -- 连板数
    first_seal_time TIME,                  -- 首次封板时间
    last_seal_time  TIME,                  -- 最终封板时间
    open_times      INTEGER,               -- 开板次数
    seal_amount     DECIMAL(18,2),         -- 封单金额(万元)
    float_mv        DECIMAL(18,2),         -- 流通市值(亿元)
    total_mv        DECIMAL(18,2),         -- 总市值(亿元)
    reason          TEXT,                  -- 涨停原因/题材
    industry        VARCHAR(50),           -- 所属行业
    area            VARCHAR(50),           -- 所属地域
    initials        VARCHAR(10),           -- 拼音首字母
    board_type      VARCHAR(10),           -- 板块类型(主板/创业板/科创板/北交所)
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(trade_date, stock_code)
);
```

### 2.2 断板记录表 (broken_board)

```sql
CREATE TABLE broken_board (
    id              BIGINT PRIMARY KEY,
    trade_date      DATE NOT NULL,         -- 断板日期
    stock_code      VARCHAR(10) NOT NULL,
    stock_name      VARCHAR(50),
    prev_board_count INTEGER,              -- 断板前连板数
    first_seal_time TIME,                  -- 首次封板时间(当天)
    open_times      INTEGER,               -- 开板次数
    close_pct       DECIMAL(8,4),          -- 收盘涨跌幅
    reason          TEXT,
    initials        VARCHAR(10),
    industry        VARCHAR(50),
    area            VARCHAR(50),
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(trade_date, stock_code)
);
```

### 2.3 个股属性表 (stock_info)

```sql
CREATE TABLE stock_info (
    stock_code      VARCHAR(10) PRIMARY KEY,
    stock_name      VARCHAR(50),
    initials        VARCHAR(10),           -- 拼音首字母
    name_keywords   VARCHAR(200),          -- 名字关键字(逗号分隔)
    area_province   VARCHAR(30),           -- 省份
    area_city       VARCHAR(30),           -- 城市
    industry_l1     VARCHAR(50),           -- 申万一级行业
    industry_l2     VARCHAR(50),           -- 申万二级行业
    concepts        TEXT,                  -- 概念板块(JSON数组)
    board_type      VARCHAR(10),           -- 主板/创业板/科创板/北交所
    list_date       DATE,                  -- 上市日期
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### 2.4 模式库表 (patterns)

```sql
CREATE TABLE patterns (
    pattern_id      VARCHAR(50) PRIMARY KEY,
    name            VARCHAR(100),          -- 模式名称
    source          VARCHAR(20),           -- auto_discovered / user_defined
    description     TEXT,                  -- 自然语言描述
    
    -- 触发条件 (JSON结构)
    trigger_config  TEXT NOT NULL,
    -- 示例: {"type":"broken_initials","initials":["ZJ","ZS"],"lookback_days":3,
    --        "target_initials":["KL"]}
    
    -- 预期结果
    expectation     TEXT,                  -- 预期描述
    probability     DECIMAL(5,4),          -- 历史概率
    
    -- 验证数据
    sample_count    INTEGER DEFAULT 0,     -- 样本数
    hit_count       INTEGER DEFAULT 0,     -- 命中次数
    confidence      DECIMAL(5,4),          -- 置信度
    lift            DECIMAL(8,4),          -- 提升度
    
    -- 历史验证记录 (JSON数组)
    evidence        TEXT,
    
    status          VARCHAR(20) DEFAULT 'active',  -- active/disabled/pending_review
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### 2.5 每日信号表 (daily_signals)

```sql
CREATE TABLE daily_signals (
    id              BIGINT PRIMARY KEY,
    signal_date     DATE NOT NULL,
    pattern_id      VARCHAR(50),
    stock_code      VARCHAR(10),
    stock_name      VARCHAR(50),
    signal_type     VARCHAR(30),           -- watch/alert/opportunity
    signal_content  TEXT,                  -- 信号详细内容
    confidence      DECIMAL(5,4),
    is_read         BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## 3. 模块详细设计

### 3.1 数据采集模块 (src/data/)

#### collector.py - 涨停数据采集器

```python
class LimitUpCollector:
    """涨停数据采集器，支持全量历史和每日增量"""
    
    def fetch_daily_limit_up(self, date: str) -> pd.DataFrame:
        """拉取指定日期涨停池数据"""
        # 优先用tushare（支持历史日期），fallback到akshare
        
    def fetch_daily_broken(self, date: str) -> pd.DataFrame:
        """拉取指定日期断板/炸板数据"""
        
    def fetch_history(self, start_date: str, end_date: str):
        """批量拉取历史数据，支持断点续传"""
        
    def incremental_update(self):
        """增量更新：检查最后入库日期，拉取到今天"""
```

#### stock_info.py - 个股属性采集

```python
class StockInfoCollector:
    """个股基本属性采集"""
    
    def get_all_stock_list(self) -> pd.DataFrame:
        """获取全部A股列表"""
        
    def get_stock_detail(self, code: str) -> dict:
        """获取单只股票的详细属性（地域、行业、概念）"""
        
    def calc_initials(self, name: str) -> str:
        """计算股票名称拼音首字母"""
        
    def extract_name_keywords(self, name: str) -> List[str]:
        """提取名称关键字（如'科技','电子'）"""
        
    def batch_update(self):
        """批量更新所有股票属性信息"""
```

#### db.py - 数据库操作

```python
class DatabaseManager:
    """DuckDB数据库管理"""
    
    def init_tables(self):
        """初始化所有表结构"""
        
    def insert_limit_up(self, df: pd.DataFrame):
        """批量写入涨停数据（去重）"""
        
    def query_limit_up(self, date: str = None, code: str = None, 
                       min_board: int = None) -> pd.DataFrame:
        """查询涨停数据"""
        
    def query_broken(self, start_date: str, end_date: str,
                     min_prev_board: int = None) -> pd.DataFrame:
        """查询断板数据"""
        
    def get_high_board_cases(self, min_board: int = 8) -> List[dict]:
        """获取所有高位连板案例"""
```

---

### 3.2 关联分析模块 (src/analysis/)

#### feature.py - 特征工程

```python
class FeatureExtractor:
    """从原始数据提取分析特征"""
    
    def extract_stock_features(self, stock_code: str, date: str) -> StockFeatures:
        """提取单只股票在指定日期的完整特征向量"""
        
    def extract_daily_features(self, date: str) -> DailyFeatures:
        """提取某天全部涨停股的特征矩阵"""

@dataclass
class StockFeatures:
    code: str
    name: str
    initials: str           # 拼音首字母
    name_keywords: List[str]
    province: str
    industry: str
    concepts: List[str]
    board_count: int
    float_mv_range: str     # 小盘/中盘/大盘
    board_type: str         # 主板/创业板/科创板
    seal_time_rank: int     # 封板时间排名（越早越前）
```

#### correlation.py - 关联关系挖掘

```python
class CorrelationEngine:
    """关联关系挖掘引擎"""
    
    def same_day_correlation(self, date: str) -> List[Correlation]:
        """同日涨停股之间的属性共现分析"""
        
    def broken_to_limit_correlation(self, date: str, 
                                     lookback_days: int = 5) -> List[Correlation]:
        """近N日断板股与当日涨停股的关联"""
        
    def historical_backtest(self, attribute_combo: dict) -> BacktestResult:
        """对属性组合做历史回测，计算条件概率"""
        
    def calc_lift(self, prob conditional: float, prob_base: float) -> float:
        """计算提升度"""

@dataclass
class Correlation:
    date: str
    source_stock: str        # 触发方
    target_stock: str        # 关联方
    relation_type: str       # same_day / broken_to_limit / competition
    shared_attributes: dict  # 共同属性
    confidence: float
    historical_count: int    # 历史上该关联出现次数
```

#### backtrack.py - 高位连板回溯

```python
class HighBoardBacktracker:
    """高位连板全路径回溯"""
    
    def find_all_high_board_cases(self, min_board: int = 8) -> List[HighBoardCase]:
        """找到所有历史高位连板案例"""
        
    def backtrack_case(self, stock_code: str, start_date: str, 
                       board_count: int) -> HighBoardCase:
        """对单个案例做全路径回溯"""
        
    def build_timeline(self, case: HighBoardCase) -> List[DaySnapshot]:
        """构建每一天的环境快照"""
        
    def extract_precursor_signals(self, case: HighBoardCase) -> List[Signal]:
        """提取启动前的前置信号"""

@dataclass 
class HighBoardCase:
    stock_code: str
    stock_name: str
    start_date: str          # 首板日期
    end_date: str            # 断板日期
    max_board: int           # 最高连板数
    timeline: List[DaySnapshot]
    precursor_signals: List[Signal]
    attributes: StockFeatures

@dataclass
class DaySnapshot:
    date: str
    board_day: int           # 第几板
    same_day_limit_ups: List[str]     # 同日涨停股
    recent_broken: List[str]          # 近期断板股
    concept_peers: List[str]          # 同概念涨停股
    market_sentiment: dict            # 市场情绪指标
```

---

### 3.3 模式库模块 (src/pattern/)

#### model.py - 模式数据结构

```python
@dataclass
class Pattern:
    pattern_id: str
    name: str
    source: str              # auto_discovered / user_defined
    description: str
    
    trigger: TriggerCondition
    expectation: str
    probability: float
    confidence: float
    sample_count: int
    evidence: List[Evidence]
    status: str              # active / disabled / pending_review

@dataclass
class TriggerCondition:
    type: str                # broken_initials / concept_rotation / competition / custom
    params: dict             # 触发参数
    
@dataclass
class Evidence:
    date: str
    trigger_stocks: List[str]
    result_stocks: List[str]
    outcome: str
```

#### matcher.py - 模式匹配引擎

```python
class PatternMatcher:
    """每日运行，将当日数据与模式库做匹配"""
    
    def match_all(self, date: str) -> List[Signal]:
        """对指定日期运行所有活跃模式的匹配"""
        
    def match_pattern(self, pattern: Pattern, date: str) -> Optional[Signal]:
        """单个模式匹配"""
        
    def generate_signal(self, pattern: Pattern, matched_data: dict) -> Signal:
        """生成指引信号"""

@dataclass
class Signal:
    date: str
    pattern_id: str
    pattern_name: str
    stock_code: str
    stock_name: str
    signal_type: str         # watch / alert / opportunity
    content: str             # 信号内容描述
    confidence: float
    historical_evidence: List[dict]
```

#### miner.py - 自动模式挖掘

```python
class PatternMiner:
    """从历史数据中自动发现关联模式"""
    
    def mine_initial_patterns(self) -> List[Pattern]:
        """挖掘首字母关联模式"""
        # 找出: 哪些首字母组合断板后，哪些首字母容易涨停
        
    def mine_concept_patterns(self) -> List[Pattern]:
        """挖掘概念板块轮动模式"""
        
    def mine_competition_patterns(self) -> List[Pattern]:
        """挖掘竞争关系模式（同属性股票谁胜出）"""
        
    def mine_sequence_patterns(self) -> List[Pattern]:
        """挖掘时序关联模式"""
        
    def filter_significant(self, patterns: List[Pattern], 
                           min_count: int = 3, min_lift: float = 2.0) -> List[Pattern]:
        """筛选统计显著的模式"""
```

#### user_input.py - 用户模式录入

```python
class UserPatternParser:
    """解析用户自然语言输入为结构化模式"""
    
    def parse(self, user_text: str) -> Pattern:
        """用LLM将用户描述解析为Pattern对象"""
        # 例: "X经常输C" → CompetitionPattern(initials_x vs initials_c, c_wins)
        
    def confirm_with_user(self, pattern: Pattern) -> bool:
        """将解析结果展示给用户确认"""
        
    def add_evidence(self, pattern_id: str, evidence_text: str):
        """为已有模式追加验证案例"""
```

---

### 3.4 RAG模块 (src/rag/)

#### vector_store.py

```python
class VectorStoreManager:
    """Chroma向量库管理"""
    
    def add_correlation_doc(self, correlation: Correlation):
        """将关联分析结果写入向量库"""
        
    def add_pattern_doc(self, pattern: Pattern):
        """将模式写入向量库"""
        
    def add_case_doc(self, case: HighBoardCase):
        """将高位连板案例写入向量库"""
        
    def search(self, query: str, top_k: int = 5, 
               filters: dict = None) -> List[SearchResult]:
        """语义检索"""
```

#### retriever.py

```python
class RAGRetriever:
    """RAG检索器 - 为对话提供上下文"""
    
    def retrieve_for_stock(self, stock_code: str, query: str) -> str:
        """检索与某只股票相关的所有分析结果"""
        
    def retrieve_for_pattern(self, keywords: List[str]) -> str:
        """检索与属性关键词相关的模式"""
        
    def retrieve_for_date(self, date: str) -> str:
        """检索某天的分析摘要"""
        
    def build_context(self, user_query: str) -> str:
        """根据用户问题构建完整context"""
```

---

### 3.5 服务层 (src/serve/)

#### app.py - FastAPI主应用

```python
app = FastAPI(title="ZM Server - 涨停关联分析")

# 路由
POST /chat              # 对话接口
GET  /signals/today     # 今日信号
GET  /signals/{date}    # 指定日期信号
POST /patterns          # 录入新模式
GET  /patterns          # 查询模式库
GET  /stocks/{code}     # 查询个股分析
POST /update            # 手动触发数据更新
GET  /health            # 健康检查
```

#### chat.py - 对话编排

```python
class ChatOrchestrator:
    """对话流程编排"""
    
    async def process(self, user_message: str, history: List) -> str:
        """
        完整对话流程:
        1. 意图识别（问个股/问板块/问信号/录入模式）
        2. RAG检索相关context
        3. 拼装prompt
        4. 调用LLM生成回答
        5. 后处理（格式化、加免责声明）
        """
```

---

## 4. 数据流设计

### 4.1 每日数据更新流

```
16:00 定时触发
    │
    ▼
拉取当日涨停池 (tushare/akshare)
    │
    ▼
拉取当日断板/炸板数据
    │
    ▼
写入DuckDB (去重+校验)
    │
    ▼
提取当日涨停股特征向量
    │
    ▼
运行关联分析
├── 同日涨停股属性共现
├── 近5日断板股关联
└── 历史回测更新
    │
    ▼
运行模式匹配
├── 遍历所有活跃模式
├── 检查触发条件
└── 生成信号
    │
    ▼
更新RAG向量库
├── 新关联结果入库
└── 新信号入库
    │
    ▼
完成 (耗时约3-5分钟)
```

### 4.2 用户对话流

```
用户: "克来机电明天怎么看"
    │
    ▼
意图识别 → 个股预期查询
    │
    ▼
提取实体: stock_name="克来机电"
    │
    ▼
RAG检索:
├── 查stock_info → 获取属性(首字母KL, 上海, 机械...)
├── 查patterns → 匹配涉及KL的模式
├── 查daily_signals → 近期是否有信号
└── 查correlations → 近期关联分析结果
    │
    ▼
拼装Prompt:
  system: "你是涨停分析助手..."
  context: [检索到的所有相关信息]
  user: "克来机电明天怎么看"
    │
    ▼
LLM生成回答:
  "根据模式库匹配，当前存在以下关联信号：
   1. 模式P-001'ZJ+ZS断板引KL'：3日前中京电子(ZJ)断板...
   2. 历史统计：KL首字母+机械行业+当前连板高度，次日涨停概率约34%
   3. 风险：近期算力板块情绪退潮...
   综合判断：偏正面，建议关注竞价..."
    │
    ▼
返回用户
```

---

## 5. 关键算法设计

### 5.1 首字母关联挖掘算法

```
输入: 2021年至今所有涨停数据 + 断板数据
输出: 首字母关联模式列表

步骤:
1. 构建"断板→涨停"事件对
   for each trade_date:
     broken_recent = 近3日断板股的首字母集合
     limit_up_today = 当日涨停股的首字母集合
     记录事件对: (broken_initials, limit_initials, date)

2. 统计共现频率
   对所有事件对，统计:
   count(A断板 & B涨停) 出现次数
   
3. 计算条件概率和提升度
   P(B涨停|A断板) = count(A断板 & B涨停) / count(A断板)
   P(B涨停) = count(B涨停) / total_days
   Lift = P(B|A) / P(B)

4. 筛选显著模式
   保留: count >= 3 AND lift >= 2.0
   
5. 输出模式列表
```

### 5.2 竞争关系识别算法

```
输入: 同日涨停且属性相似的股票对
输出: 竞争胜负模式

步骤:
1. 定义"竞争对": 同日涨停 & (首字母相同 OR 同概念 OR 同行业)
2. 定义"胜出": 后续连板数更高的那一方
3. 统计历史胜负:
   对每对竞争关系(A vs B)，记录谁胜出
4. 寻找规律:
   如果A对B胜率 > 70% 且样本 >= 3，标记为竞争模式
5. 提取胜负条件:
   分析胜出方的共性属性（如市值更小、封板更早等）
```

---

## 6. 部署架构

### 6.1 阿里云部署拓扑

```
┌─────────────────────────────────────────────┐
│                 阿里云 VPC                     │
│                                               │
│  ┌─────────────────────────────────────┐     │
│  │  ECS (2核4G, Ubuntu 22.04)           │     │
│  │  ├── FastAPI服务 (端口8000)          │     │
│  │  ├── 定时任务 (crontab)             │     │
│  │  ├── Chroma向量库 (本地文件)          │     │
│  │  └── DuckDB (本地文件)              │     │
│  └──────────────┬──────────────────────┘     │
│                 │ HTTP                         │
│                 ▼                             │
│  ┌─────────────────────────────────────┐     │
│  │  PAI-EAS (按需启停)                   │     │
│  │  └── vLLM推理服务 (Qwen2.5-14B)     │     │
│  └─────────────────────────────────────┘     │
│                                               │
│  ┌─────────────────────────────────────┐     │
│  │  OSS (数据备份)                       │     │
│  │  ├── duckdb备份                      │     │
│  │  ├── 模型权重                         │     │
│  │  └── 日志归档                         │     │
│  └─────────────────────────────────────┘     │
└─────────────────────────────────────────────┘
```

### 6.2 低成本替代方案

如果不想常驻GPU，可以用阿里云百炼API替代PAI-EAS：

```
ECS (2核4G)
├── FastAPI服务
├── 定时任务
├── Chroma + DuckDB
└── LLM调用 → 百炼API (通义千问，按token计费)
    费用: 约0.008元/千token，日均对话50次约1元/天
```

---

## 7. 接口设计

### 7.1 对话接口

```
POST /api/v1/chat
Request:
{
    "message": "克来机电明天怎么看",
    "session_id": "optional-session-id",
    "stream": false
}

Response:
{
    "reply": "根据模式库分析...",
    "signals": [...],         // 命中的信号
    "patterns_matched": [...], // 匹配的模式
    "disclaimer": "以上分析仅供参考，不构成投资建议。"
}
```

### 7.2 模式录入接口

```
POST /api/v1/patterns
Request:
{
    "description": "我发现ZJ首字母断板后，KL首字母经常涨停",
    "evidence": [
        {"date": "2024-03-05", "detail": "中基健康断板后克来机电涨停"}
    ]
}

Response:
{
    "pattern_id": "P-042",
    "parsed_trigger": {...},
    "status": "pending_review",
    "message": "模式已解析，请确认是否激活"
}
```

### 7.3 信号查询接口

```
GET /api/v1/signals/today

Response:
{
    "date": "2026-12-14",
    "signals": [
        {
            "pattern_name": "ZJ+ZS断板引KL",
            "stock": "克来机电(603960)",
            "signal_type": "opportunity",
            "content": "中京电子(ZJ)今日断板...",
            "confidence": 0.75
        }
    ]
}
```
