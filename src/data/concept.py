"""
概念板块映射模块
建立 股票 ↔ 概念板块 的多对多映射关系
"""
from __future__ import annotations

import json
import time
from typing import Optional

import akshare as ak
import pandas as pd
from loguru import logger

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config import REQUEST_INTERVAL, MAX_RETRIES, RETRY_DELAY
from src.data.db import DatabaseManager


class ConceptCollector:
    """概念板块数据采集"""

    def __init__(self, db: DatabaseManager):
        self.db = db
        self._concept_map: Optional[dict] = None  # {stock_code: [concept1, concept2, ...]}

    def fetch_all_concepts(self) -> list[str]:
        """
        获取所有概念板块名称列表
        
        Returns:
            概念板块名称列表，如 ['人工智能', '华为概念', '算力', ...]
        """
        try:
            df = ak.stock_board_concept_name_em()
            if df is not None and not df.empty:
                concepts = df['板块名称'].tolist()
                logger.info(f"获取到 {len(concepts)} 个概念板块")
                return concepts
        except Exception as e:
            logger.error(f"获取概念板块列表失败: {e}")
        return []

    def fetch_concept_stocks(self, concept_name: str) -> list[str]:
        """
        获取某个概念板块的成分股代码列表
        
        Args:
            concept_name: 概念板块名称，如 '人工智能'
            
        Returns:
            股票完整代码列表，如 ['002559.SZ', '603960.SH', ...]
        """
        for attempt in range(MAX_RETRIES):
            try:
                df = ak.stock_board_concept_cons_em(symbol=concept_name)
                if df is not None and not df.empty:
                    codes = []
                    for raw_code in df['代码'].tolist():
                        code = str(raw_code).zfill(6)
                        if code.startswith('6'):
                            codes.append(f"{code}.SH")
                        elif code.startswith('8') or code.startswith('4'):
                            codes.append(f"{code}.BJ")
                        else:
                            codes.append(f"{code}.SZ")
                    return codes
                return []
            except Exception as e:
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAY * (attempt + 1))
                else:
                    logger.debug(f"获取概念 '{concept_name}' 成分股失败: {e}")
                    return []

    def build_stock_concept_map(self, concepts: Optional[list[str]] = None):
        """
        构建完整的 "股票 → 概念列表" 映射并写入数据库
        
        Args:
            concepts: 指定概念列表，为None则拉取全部概念
        """
        if concepts is None:
            concepts = self.fetch_all_concepts()

        if not concepts:
            logger.error("概念板块列表为空，无法建立映射")
            return

        logger.info(f"开始构建概念映射，共 {len(concepts)} 个概念板块...")

        # 内存中构建映射: stock_code -> [concept1, concept2, ...]
        stock_concept_map: dict[str, list[str]] = {}
        success_count = 0
        fail_count = 0

        for i, concept_name in enumerate(concepts):
            try:
                stocks = self.fetch_concept_stocks(concept_name)
                if stocks:
                    for code in stocks:
                        if code not in stock_concept_map:
                            stock_concept_map[code] = []
                        stock_concept_map[code].append(concept_name)
                    success_count += 1
                else:
                    fail_count += 1

                # 进度日志
                if (i + 1) % 50 == 0:
                    logger.info(f"概念映射进度: {i + 1}/{len(concepts)}, "
                                f"已覆盖 {len(stock_concept_map)} 只股票")

                # 限速
                time.sleep(REQUEST_INTERVAL)

            except Exception as e:
                logger.debug(f"处理概念 '{concept_name}' 异常: {e}")
                fail_count += 1
                continue

        # 保存到数据库
        self._save_concept_map(stock_concept_map)
        self._concept_map = stock_concept_map

        logger.info(
            f"概念映射构建完成: {success_count} 个板块成功, "
            f"{fail_count} 个失败, 覆盖 {len(stock_concept_map)} 只股票"
        )

    def _save_concept_map(self, mapping: dict[str, list[str]]):
        """将概念映射写入stock_info表的concepts字段"""
        update_count = 0
        for code, concept_list in mapping.items():
            concepts_json = json.dumps(concept_list, ensure_ascii=False)
            try:
                self.db.conn.execute(
                    "UPDATE stock_info SET concepts = ?, updated_at = CURRENT_TIMESTAMP WHERE stock_code = ?",
                    [concepts_json, code]
                )
                update_count += 1
            except Exception:
                pass

        logger.info(f"概念映射已更新到 {update_count} 只股票记录")

    def get_stock_concepts(self, stock_code: str) -> list[str]:
        """
        查询某只股票所属的概念板块列表
        
        Args:
            stock_code: 完整代码，如 '002559.SZ'
            
        Returns:
            概念板块名称列表
        """
        # 优先从内存缓存读取
        if self._concept_map and stock_code in self._concept_map:
            return self._concept_map[stock_code]

        # 从数据库读取
        info = self.db.get_stock_info(stock_code)
        if info and info.get('concepts'):
            try:
                return json.loads(info['concepts']) if isinstance(info['concepts'], str) else []
            except json.JSONDecodeError:
                return []
        return []

    def get_concept_stocks(self, concept_name: str) -> list[str]:
        """
        查询某个概念板块的成分股
        
        从已存储的stock_info表中筛选包含该概念的股票
        """
        df = self.db.conn.execute(
            "SELECT stock_code FROM stock_info WHERE concepts LIKE ?",
            [f'%{concept_name}%']
        ).df()
        return df['stock_code'].tolist() if not df.empty else []

    def incremental_update_concepts(self):
        """
        增量更新概念映射（只更新新增或变动的概念）
        建议每周运行一次
        """
        logger.info("开始增量更新概念映射...")
        # 全量重建（因为概念板块成分变动频繁）
        self.build_stock_concept_map()
        logger.info("概念映射增量更新完成")
