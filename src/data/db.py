"""
数据库操作封装模块
使用 DuckDB 作为结构化数据存储
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import duckdb
import numpy as np
import pandas as pd
from loguru import logger

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config import DB_PATH, TABLE_LIMIT_UP, TABLE_BROKEN, TABLE_STOCK_INFO, TABLE_PATTERN, TABLE_SIGNAL


class DatabaseManager:
    """DuckDB 数据库管理器"""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or str(DB_PATH)
        self.conn: Optional[duckdb.DuckDBPyConnection] = None
        self._connect()

    def _connect(self):
        """建立数据库连接"""
        self.conn = duckdb.connect(self.db_path)
        logger.info(f"数据库已连接: {self.db_path}")

    def close(self):
        """关闭连接"""
        if self.conn:
            self.conn.close()
            self.conn = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    # ==================== 建表 ====================

    def init_tables(self):
        """初始化所有表结构"""
        self._create_limit_up_table()
        self._create_broken_table()
        self._create_stock_info_table()
        self._create_pattern_table()
        self._create_signal_table()
        self._create_sync_state_table()
        self._create_holders_table()
        logger.info("数据库表初始化完成")

    def _create_limit_up_table(self):
        """创建涨停池表"""
        self.conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {TABLE_LIMIT_UP} (
                id INTEGER PRIMARY KEY,
                trade_date VARCHAR(10) NOT NULL,
                stock_code VARCHAR(10) NOT NULL,
                stock_name VARCHAR(50),
                board_count INTEGER DEFAULT 1,
                first_seal_time VARCHAR(10),
                last_seal_time VARCHAR(10),
                open_times INTEGER DEFAULT 0,
                seal_amount DOUBLE,
                float_mv DOUBLE,
                total_mv DOUBLE,
                up_stat VARCHAR(20),
                reason TEXT,
                turnover_rate DOUBLE,
                turnover_rate_f DOUBLE,
                volume_ratio DOUBLE,
                industry VARCHAR(50),
                area VARCHAR(50),
                concepts TEXT,
                initials VARCHAR(10),
                board_type VARCHAR(10),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(trade_date, stock_code)
            )
        """)

    def _create_broken_table(self):
        """创建断板记录表"""
        self.conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {TABLE_BROKEN} (
                id INTEGER PRIMARY KEY,
                trade_date VARCHAR(10) NOT NULL,
                stock_code VARCHAR(10) NOT NULL,
                stock_name VARCHAR(50),
                prev_board_count INTEGER,
                first_seal_time VARCHAR(10),
                open_times INTEGER DEFAULT 0,
                close_pct DOUBLE,
                change_pct DOUBLE,
                reason TEXT,
                turnover_rate_f DOUBLE,
                industry VARCHAR(50),
                area VARCHAR(50),
                initials VARCHAR(10),
                concepts TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(trade_date, stock_code)
            )
        """)

    def _create_stock_info_table(self):
        """创建个股属性表"""
        self.conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {TABLE_STOCK_INFO} (
                stock_code VARCHAR(10) PRIMARY KEY,
                stock_name VARCHAR(50),
                initials VARCHAR(10),
                name_keywords VARCHAR(200),
                area_province VARCHAR(30),
                area_city VARCHAR(30),
                industry_l1 VARCHAR(50),
                industry_l2 VARCHAR(50),
                concepts TEXT,
                board_type VARCHAR(10),
                list_date DATE,
                float_mv DOUBLE,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

    def _create_pattern_table(self):
        """创建模式库表"""
        self.conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {TABLE_PATTERN} (
                pattern_id VARCHAR(50) PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                source VARCHAR(20) DEFAULT 'user_defined',
                description TEXT,
                trigger_config TEXT NOT NULL,
                expectation TEXT,
                probability DOUBLE,
                confidence DOUBLE,
                sample_count INTEGER DEFAULT 0,
                hit_count INTEGER DEFAULT 0,
                lift DOUBLE,
                evidence TEXT,
                status VARCHAR(20) DEFAULT 'pending_review',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

    def _create_signal_table(self):
        """创建每日信号表"""
        self.conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {TABLE_SIGNAL} (
                id INTEGER PRIMARY KEY,
                signal_date VARCHAR(10) NOT NULL,
                pattern_id VARCHAR(50),
                pattern_name VARCHAR(100),
                stock_code VARCHAR(10),
                stock_name VARCHAR(50),
                signal_type VARCHAR(30),
                signal_content TEXT,
                confidence DOUBLE,
                evidence_detail TEXT,
                is_read BOOLEAN DEFAULT FALSE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

    def _create_sync_state_table(self):
        """创建数据同步状态表（用于断点续传）"""
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS sync_state (
                task_name VARCHAR(50) PRIMARY KEY,
                last_date VARCHAR(20),
                last_sync_at TIMESTAMP,
                total_records INTEGER DEFAULT 0
            )
        """)

    def _create_holders_table(self):
        """创建十大股东表"""
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS stock_holders (
                id INTEGER PRIMARY KEY,
                stock_code VARCHAR(10) NOT NULL,
                ann_date VARCHAR(10),
                end_date VARCHAR(10),
                holder_name VARCHAR(200),
                hold_amount DOUBLE,
                hold_ratio DOUBLE,
                hold_share_type VARCHAR(30),
                rank INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # 索引: 按股票代码查询
        self.conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_holders_code ON stock_holders(stock_code)
        """)
        # 索引: 按股东名查询（找同股东股票）
        self.conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_holders_name ON stock_holders(holder_name)
        """)

    # ==================== 涨停数据写入 ====================

    def insert_limit_up(self, df: pd.DataFrame) -> int:
        """
        批量写入涨停数据，自动去重
        
        Args:
            df: 包含涨停数据的DataFrame，需有 trade_date, stock_code 列
            
        Returns:
            成功插入的行数
        """
        if df.empty:
            return 0

        # 生成自增ID
        max_id = self.conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {TABLE_LIMIT_UP}").fetchone()[0]
        df = df.copy()
        df['id'] = range(max_id + 1, max_id + len(df) + 1)

        # 使用 INSERT OR IGNORE 去重
        columns = [c for c in df.columns if c in self._get_table_columns(TABLE_LIMIT_UP)]
        placeholders = ', '.join(['?' for _ in columns])
        col_names = ', '.join(columns)

        insert_sql = f"INSERT OR IGNORE INTO {TABLE_LIMIT_UP} ({col_names}) VALUES ({placeholders})"

        inserted = 0
        for _, row in df[columns].iterrows():
            try:
                values = [self._to_native(v) for v in row.values]
                self.conn.execute(insert_sql, values)
                inserted += 1
            except Exception as e:
                logger.debug(f"插入涨停记录失败: {row.get('stock_code', '?')} - {e}")

        logger.info(f"涨停数据写入: {inserted}/{len(df)} 条成功")
        return inserted

    def insert_broken(self, df: pd.DataFrame) -> int:
        """批量写入断板数据"""
        if df.empty:
            return 0

        max_id = self.conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {TABLE_BROKEN}").fetchone()[0]
        df = df.copy()
        df['id'] = range(max_id + 1, max_id + len(df) + 1)

        columns = [c for c in df.columns if c in self._get_table_columns(TABLE_BROKEN)]
        placeholders = ', '.join(['?' for _ in columns])
        col_names = ', '.join(columns)

        insert_sql = f"INSERT OR IGNORE INTO {TABLE_BROKEN} ({col_names}) VALUES ({placeholders})"

        inserted = 0
        for _, row in df[columns].iterrows():
            try:
                values = [self._to_native(v) for v in row.values]
                self.conn.execute(insert_sql, values)
                inserted += 1
            except Exception as e:
                logger.debug(f"插入断板记录失败: {row.get('stock_code', '?')} - {e}")

        logger.info(f"断板数据写入: {inserted}/{len(df)} 条成功")
        return inserted

    # ==================== 查询接口 ====================

    def query_limit_up(self, trade_date: Optional[str] = None,
                       stock_code: Optional[str] = None,
                       stock_name: Optional[str] = None,
                       min_board: Optional[int] = None,
                       initials: Optional[str] = None,
                       area: Optional[str] = None,
                       industry: Optional[str] = None,
                       start_date: Optional[str] = None,
                       end_date: Optional[str] = None) -> pd.DataFrame:
        """
        查询涨停数据（支持多条件组合）
        """
        conditions = []
        params = []

        if trade_date:
            conditions.append("trade_date = ?")
            params.append(trade_date)
        if start_date and end_date:
            conditions.append("trade_date BETWEEN ? AND ?")
            params.extend([start_date, end_date])
        elif start_date:
            conditions.append("trade_date >= ?")
            params.append(start_date)
        elif end_date:
            conditions.append("trade_date <= ?")
            params.append(end_date)
        if stock_code:
            conditions.append("stock_code = ?")
            params.append(stock_code)
        if stock_name:
            conditions.append("stock_name LIKE ?")
            params.append(f"%{stock_name}%")
        if min_board:
            conditions.append("board_count >= ?")
            params.append(min_board)
        if initials:
            conditions.append("initials = ?")
            params.append(initials)
        if area:
            conditions.append("area = ?")
            params.append(area)
        if industry:
            conditions.append("industry = ?")
            params.append(industry)

        where_clause = "WHERE " + " AND ".join(conditions) if conditions else ""
        sql = f"SELECT * FROM {TABLE_LIMIT_UP} {where_clause} ORDER BY trade_date DESC, board_count DESC"

        return self.conn.execute(sql, params).df()

    def query_broken(self, start_date: Optional[str] = None,
                     end_date: Optional[str] = None,
                     min_prev_board: Optional[int] = None,
                     stock_code: Optional[str] = None,
                     initials: Optional[str] = None) -> pd.DataFrame:
        """查询断板数据"""
        conditions = []
        params = []

        if start_date:
            conditions.append("trade_date >= ?")
            params.append(start_date)
        if end_date:
            conditions.append("trade_date <= ?")
            params.append(end_date)
        if min_prev_board:
            conditions.append("prev_board_count >= ?")
            params.append(min_prev_board)
        if stock_code:
            conditions.append("stock_code = ?")
            params.append(stock_code)
        if initials:
            conditions.append("initials = ?")
            params.append(initials)

        where_clause = "WHERE " + " AND ".join(conditions) if conditions else ""
        sql = f"SELECT * FROM {TABLE_BROKEN} {where_clause} ORDER BY trade_date DESC"

        return self.conn.execute(sql, params).df()

    def get_high_board_cases(self, min_board: int = 8) -> pd.DataFrame:
        """
        获取所有历史高位连板案例（连板数 >= min_board）
        按连板数降序、日期降序排列
        """
        sql = f"""
            SELECT * FROM {TABLE_LIMIT_UP} 
            WHERE board_count >= ?
            ORDER BY board_count DESC, trade_date DESC
        """
        return self.conn.execute(sql, [min_board]).df()

    def get_trade_dates(self, start_date: str, end_date: str) -> list[str]:
        """获取已存储的交易日列表"""
        sql = f"""
            SELECT DISTINCT trade_date FROM {TABLE_LIMIT_UP} 
            WHERE trade_date BETWEEN ? AND ?
            ORDER BY trade_date
        """
        result = self.conn.execute(sql, [start_date, end_date]).fetchall()
        return [str(row[0]) for row in result]

    def get_latest_trade_date(self) -> Optional[str]:
        """获取数据库中最新的交易日期"""
        result = self.conn.execute(
            f"SELECT MAX(trade_date) FROM {TABLE_LIMIT_UP}"
        ).fetchone()
        if result and result[0]:
            return str(result[0])
        return None

    def insert_holders(self, df: pd.DataFrame) -> int:
        """批量写入十大股东数据"""
        if df.empty:
            return 0

        max_id = self.conn.execute("SELECT COALESCE(MAX(id), 0) FROM stock_holders").fetchone()[0]
        df = df.copy()
        df['id'] = range(max_id + 1, max_id + len(df) + 1)

        columns = ['id', 'stock_code', 'ann_date', 'end_date', 'holder_name',
                   'hold_amount', 'hold_ratio', 'hold_share_type', 'rank']
        available_cols = [c for c in columns if c in df.columns]
        placeholders = ', '.join(['?' for _ in available_cols])
        col_names = ', '.join(available_cols)

        insert_sql = f"INSERT INTO stock_holders ({col_names}) VALUES ({placeholders})"

        inserted = 0
        for _, row in df[available_cols].iterrows():
            try:
                values = [self._to_native(v) for v in row.values]
                self.conn.execute(insert_sql, values)
                inserted += 1
            except Exception as e:
                logger.debug(f"插入股东记录失败: {row.get('holder_name', '?')} - {e}")

        return inserted

    def get_stocks_by_holder(self, holder_name: str) -> pd.DataFrame:
        """查询同一股东持有的所有股票"""
        return self.conn.execute(
            "SELECT DISTINCT stock_code, holder_name, hold_ratio FROM stock_holders "
            "WHERE holder_name LIKE ? ORDER BY hold_ratio DESC",
            [f'%{holder_name}%']
        ).df()

    def get_holders_for_stock(self, stock_code: str) -> pd.DataFrame:
        """获取某只股票的十大股东"""
        return self.conn.execute(
            "SELECT * FROM stock_holders WHERE stock_code = ? ORDER BY rank",
            [stock_code]
        ).df()

    def get_shared_holder_stocks(self, stock_codes: list[str]) -> list[dict]:
        """
        查找一组股票中的共同股东
        返回: [{"holder": "XX投资", "stocks": ["600712.SH", "000721.SZ"], "ratios": [8.5, 6.2]}]
        """
        placeholders = ','.join(['?' for _ in stock_codes])
        df = self.conn.execute(f"""
            SELECT holder_name, 
                   LIST(DISTINCT stock_code) as stocks,
                   COUNT(DISTINCT stock_code) as stock_count
            FROM stock_holders 
            WHERE stock_code IN ({placeholders})
            GROUP BY holder_name
            HAVING COUNT(DISTINCT stock_code) >= 2
            ORDER BY stock_count DESC
        """, stock_codes).df()

        results = []
        for _, row in df.iterrows():
            results.append({
                'holder': row['holder_name'],
                'stocks': row['stocks'] if isinstance(row['stocks'], list) else str(row['stocks']),
                'count': int(row['stock_count'])
            })
        return results

    # ==================== 个股属性 ====================

    def upsert_stock_info(self, df: pd.DataFrame) -> int:
        """插入或更新个股属性信息"""
        count = 0
        for _, row in df.iterrows():
            try:
                self.conn.execute(f"""
                    INSERT OR REPLACE INTO {TABLE_STOCK_INFO}
                    (stock_code, stock_name, initials, name_keywords,
                     area_province, area_city, industry_l1, industry_l2,
                     concepts, board_type, list_date, float_mv, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """, list(row.values) if len(row) == 12 else [
                    row.get('stock_code'), row.get('stock_name'),
                    row.get('initials'), row.get('name_keywords'),
                    row.get('area_province'), row.get('area_city'),
                    row.get('industry_l1'), row.get('industry_l2'),
                    row.get('concepts'), row.get('board_type'),
                    row.get('list_date'), row.get('float_mv')
                ])
                count += 1
            except Exception as e:
                logger.debug(f"更新股票属性失败: {row.get('stock_code', '?')} - {e}")
        logger.info(f"个股属性更新: {count} 条")
        return count

    def get_stock_info(self, stock_code: str) -> Optional[dict]:
        """查询单只股票属性"""
        result = self.conn.execute(
            f"SELECT * FROM {TABLE_STOCK_INFO} WHERE stock_code = ?", [stock_code]
        ).fetchdf()
        if result.empty:
            return None
        return result.iloc[0].to_dict()

    def get_stock_by_initials(self, initials: str) -> pd.DataFrame:
        """按首字母查询股票"""
        return self.conn.execute(
            f"SELECT * FROM {TABLE_STOCK_INFO} WHERE initials = ?", [initials]
        ).df()

    # ==================== 模式库 ====================

    def insert_pattern(self, pattern: dict) -> str:
        """插入新模式"""
        pattern_id = pattern.get('pattern_id', f"P-{datetime.now().strftime('%Y%m%d%H%M%S')}")
        pattern['pattern_id'] = pattern_id

        # JSON字段序列化
        if isinstance(pattern.get('trigger_config'), dict):
            pattern['trigger_config'] = json.dumps(pattern['trigger_config'], ensure_ascii=False)
        if isinstance(pattern.get('evidence'), list):
            pattern['evidence'] = json.dumps(pattern['evidence'], ensure_ascii=False)

        columns = ['pattern_id', 'name', 'source', 'description', 'trigger_config',
                   'expectation', 'probability', 'confidence', 'sample_count',
                   'hit_count', 'lift', 'evidence', 'status']

        values = [pattern.get(c) for c in columns]
        placeholders = ', '.join(['?' for _ in columns])
        col_names = ', '.join(columns)

        self.conn.execute(
            f"INSERT OR REPLACE INTO {TABLE_PATTERN} ({col_names}) VALUES ({placeholders})",
            values
        )
        logger.info(f"模式已保存: {pattern_id} - {pattern.get('name', '')}")
        return pattern_id

    def get_active_patterns(self) -> list[dict]:
        """获取所有活跃模式"""
        df = self.conn.execute(
            f"SELECT * FROM {TABLE_PATTERN} WHERE status = 'active'"
        ).df()
        patterns = []
        for _, row in df.iterrows():
            p = row.to_dict()
            # 反序列化JSON字段
            if p.get('trigger_config') and isinstance(p['trigger_config'], str):
                p['trigger_config'] = json.loads(p['trigger_config'])
            if p.get('evidence') and isinstance(p['evidence'], str):
                p['evidence'] = json.loads(p['evidence'])
            patterns.append(p)
        return patterns

    def update_pattern_stats(self, pattern_id: str, hit_count: int = None,
                             confidence: float = None, status: str = None):
        """更新模式统计"""
        updates = []
        params = []
        if hit_count is not None:
            updates.append("hit_count = ?")
            params.append(hit_count)
        if confidence is not None:
            updates.append("confidence = ?")
            params.append(confidence)
        if status:
            updates.append("status = ?")
            params.append(status)
        updates.append("updated_at = CURRENT_TIMESTAMP")
        params.append(pattern_id)

        sql = f"UPDATE {TABLE_PATTERN} SET {', '.join(updates)} WHERE pattern_id = ?"
        self.conn.execute(sql, params)

    # ==================== 信号 ====================

    def insert_signal(self, signal: dict) -> int:
        """插入一条信号"""
        max_id = self.conn.execute(f"SELECT COALESCE(MAX(id), 0) FROM {TABLE_SIGNAL}").fetchone()[0]
        signal['id'] = max_id + 1
        self.conn.execute(f"""
            INSERT INTO {TABLE_SIGNAL} 
            (id, signal_date, pattern_id, pattern_name, stock_code, stock_name,
             signal_type, signal_content, confidence, evidence_detail)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [signal['id'], signal.get('signal_date'), signal.get('pattern_id'),
              signal.get('pattern_name'), signal.get('stock_code'), signal.get('stock_name'),
              signal.get('signal_type'), signal.get('signal_content'),
              signal.get('confidence'), signal.get('evidence_detail')])
        return signal['id']

    def get_today_signals(self, trade_date: str = None) -> pd.DataFrame:
        """获取指定日期的信号"""
        if not trade_date:
            trade_date = str(date.today())
        return self.conn.execute(
            f"SELECT * FROM {TABLE_SIGNAL} WHERE signal_date = ? ORDER BY confidence DESC",
            [trade_date]
        ).df()

    # ==================== 同步状态（断点续传） ====================

    def get_last_sync_date(self, task_name: str = "limit_up") -> Optional[str]:
        """获取指定任务最后同步日期"""
        result = self.conn.execute(
            "SELECT last_date FROM sync_state WHERE task_name = ?", [task_name]
        ).fetchone()
        if result and result[0]:
            return str(result[0])
        return None

    def update_sync_state(self, task_name: str, last_date: str, total_records: int = 0):
        """更新同步状态"""
        self.conn.execute("""
            INSERT OR REPLACE INTO sync_state (task_name, last_date, last_sync_at, total_records)
            VALUES (?, ?, CURRENT_TIMESTAMP, ?)
        """, [task_name, last_date, total_records])

    # ==================== 统计信息 ====================

    def get_stats(self) -> dict:
        """获取数据库统计概览"""
        stats = {}
        for table in [TABLE_LIMIT_UP, TABLE_BROKEN, TABLE_STOCK_INFO, TABLE_PATTERN, TABLE_SIGNAL]:
            try:
                count = self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                stats[table] = count
            except Exception:
                stats[table] = 0

        latest = self.conn.execute(f"SELECT MAX(trade_date) FROM {TABLE_LIMIT_UP}").fetchone()
        stats['latest_trade_date'] = str(latest[0]) if latest and latest[0] else None
        return stats

    # ==================== 工具方法 ====================

    @staticmethod
    def _to_native(val):
        """将 numpy/pandas 类型转为 Python 原生类型，解决DuckDB类型兼容问题"""
        if val is None or (isinstance(val, float) and np.isnan(val)):
            return None
        if isinstance(val, (np.integer,)):
            return int(val)
        if isinstance(val, (np.floating,)):
            return float(val)
        if isinstance(val, (pd.Timestamp, datetime)):
            return val.strftime('%Y-%m-%d')
        if isinstance(val, date):
            return str(val)
        if isinstance(val, np.bool_):
            return bool(val)
        return val

    def _get_table_columns(self, table_name: str) -> list[str]:
        """获取表的列名列表"""
        result = self.conn.execute(f"DESCRIBE {table_name}").fetchall()
        return [row[0] for row in result]
