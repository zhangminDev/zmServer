"""
涨停数据采集器
支持 tushare(主) + akshare(备) 双数据源
提供全量历史拉取和每日增量更新
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Optional

import akshare as ak
import pandas as pd
import tushare as ts
from loguru import logger
from tqdm import tqdm

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config import (
    TUSHARE_TOKEN, REQUEST_INTERVAL, MAX_RETRIES, RETRY_DELAY,
    DATA_START_DATE
)
from src.data.db import DatabaseManager
from src.data.stock_info import StockInfoCollector


class LimitUpCollector:
    """涨停数据采集器"""

    def __init__(self, db: DatabaseManager):
        self.db = db
        self.stock_collector = StockInfoCollector(db)
        self._ts_pro = None
        if TUSHARE_TOKEN:
            ts.set_token(TUSHARE_TOKEN)
            self._ts_pro = ts.pro_api()
            logger.info("tushare Pro 已初始化")
        else:
            logger.warning("未配置 TUSHARE_TOKEN，将仅使用 akshare（历史数据受限）")

    # ==================== 核心拉取方法 ====================

    def fetch_limit_up_by_tushare(self, trade_date: str) -> pd.DataFrame:
        """
        通过 tushare 拉取指定日期的涨停池数据
        
        Args:
            trade_date: 交易日期，格式 '20240305' 或 '2024-03-05'
            
        Returns:
            DataFrame 包含标准化字段
        """
        if not self._ts_pro:
            return self.fetch_limit_up_by_akshare(trade_date)

        date_str = trade_date.replace('-', '')

        for attempt in range(MAX_RETRIES):
            try:
                df = self._ts_pro.limit_list_d(
                    trade_date=date_str,
                    limit_type='U'
                )

                if df is None or df.empty:
                    return pd.DataFrame()

                n = len(df)
                # 一次性构建DataFrame确保各列长度一致
                result = pd.DataFrame({
                    'trade_date': [date_str] * n,
                    'stock_code': df['ts_code'].values,
                    'stock_name': df['name'].values,
                    'board_count': df['limit_times'].values if 'limit_times' in df.columns else [1]*n,
                    'first_seal_time': df['first_time'].fillna('').values if 'first_time' in df.columns else ['']*n,
                    'last_seal_time': df['last_time'].fillna('').values if 'last_time' in df.columns else ['']*n,
                    'open_times': df['open_times'].fillna(0).values if 'open_times' in df.columns else [0]*n,
                    'seal_amount': df['fd_amount'].fillna(0).values if 'fd_amount' in df.columns else [0]*n,
                    'float_mv': df['float_mv'].fillna(0).values if 'float_mv' in df.columns else [0]*n,
                    'total_mv': df['total_mv'].fillna(0).values if 'total_mv' in df.columns else [0]*n,
                    'up_stat': df['up_stat'].fillna('').values if 'up_stat' in df.columns else ['']*n,
                    'reason': df['limit_reason'].fillna('').values if 'limit_reason' in df.columns else ['']*n,
                    'industry': [''] * n,
                    'area': [''] * n,
                    'concepts': [''] * n,
                    'board_type': df['board_type'].fillna('').values if 'board_type' in df.columns else ['']*n,
                })

                # 计算首字母
                result['initials'] = result['stock_name'].apply(
                    StockInfoCollector.calc_initials
                )

                return result

            except Exception as e:
                err_msg = str(e)
                if '权限' in err_msg or '积分' in err_msg:
                    logger.warning(f"tushare权限不足，fallback到akshare")
                    return self.fetch_limit_up_by_akshare(trade_date)
                if attempt < MAX_RETRIES - 1:
                    wait = RETRY_DELAY * (attempt + 1)
                    logger.warning(f"tushare拉取 {date_str} 失败({e})，{wait}秒后重试...")
                    time.sleep(wait)
                else:
                    logger.error(f"tushare拉取 {date_str} 最终失败: {e}")
                    return self.fetch_limit_up_by_akshare(trade_date)

        return pd.DataFrame()

    def fetch_limit_up_by_akshare(self, trade_date: str) -> pd.DataFrame:
        """
        通过 akshare 拉取涨停池数据
        支持历史日期查询（东方财富接口）
        """
        date_str = trade_date.replace('-', '')

        try:
            # akshare 东方财富涨停池，支持date参数
            try:
                df = ak.stock_zt_pool_em(date=date_str)
            except TypeError:
                df = ak.stock_zt_pool_em()

            if df is None or df.empty:
                return pd.DataFrame()

            n = len(df)
            # 标准化: 一次性构建DataFrame确保各列长度一致
            result = pd.DataFrame({
                'trade_date': [date_str] * n,
                'stock_code': df['代码'].apply(
                    lambda x: f"{str(x).zfill(6)}.{'SH' if str(x).startswith('6') else 'SZ'}"
                ).values,
                'stock_name': df['名称'].values,
                'board_count': df['连板数'].values if '连板数' in df.columns else [1]*n,
                'first_seal_time': df['首次封板时间'].values if '首次封板时间' in df.columns else ['']*n,
                'last_seal_time': df['最后封板时间'].values if '最后封板时间' in df.columns else ['']*n,
                'open_times': df['炸板次数'].values if '炸板次数' in df.columns else [0]*n,
                'seal_amount': df['封板资金'].values if '封板资金' in df.columns else [0]*n,
                'float_mv': df['流通市值'].values if '流通市值' in df.columns else [0]*n,
                'total_mv': df['总市值'].values if '总市值' in df.columns else [0]*n,
                'up_stat': df['涨停统计'].values if '涨停统计' in df.columns else ['']*n,
                'reason': df['所属行业'].values if '所属行业' in df.columns else ['']*n,
                'industry': df['所属行业'].values if '所属行业' in df.columns else ['']*n,
                'area': [''] * n,
                'concepts': [''] * n,
                'board_type': [''] * n,
            })

            # 计算首字母
            result['initials'] = result['stock_name'].apply(
                StockInfoCollector.calc_initials
            )

            return result

        except Exception as e:
            logger.error(f"akshare拉取 {date_str} 涨停数据失败: {e}")
            return pd.DataFrame()

    def fetch_broken_by_tushare(self, trade_date: str) -> pd.DataFrame:
        """拉取指定日期断板/炸板数据"""
        if not self._ts_pro:
            return self.fetch_broken_by_akshare(trade_date)

        date_str = trade_date.replace('-', '')

        try:
            df = self._ts_pro.limit_list_d(
                trade_date=date_str,
                limit_type='Z'  # Z = 炸板
            )

            if df is None or df.empty:
                return pd.DataFrame()

            n = len(df)
            result = pd.DataFrame({
                'trade_date': [date_str] * n,
                'stock_code': df['ts_code'].values,
                'stock_name': df['name'].values,
                'prev_board_count': (df['limit_times'].fillna(1) - 1).values if 'limit_times' in df.columns else [0]*n,
                'first_seal_time': df['first_time'].fillna('').values if 'first_time' in df.columns else ['']*n,
                'open_times': df['open_times'].fillna(0).values if 'open_times' in df.columns else [0]*n,
                'close_pct': df['pct_chg'].fillna(0).values if 'pct_chg' in df.columns else [0]*n,
                'change_pct': df['pct_chg'].fillna(0).values if 'pct_chg' in df.columns else [0]*n,
                'reason': df['limit_reason'].fillna('').values if 'limit_reason' in df.columns else ['']*n,
                'industry': [''] * n,
                'area': [''] * n,
                'initials': df['name'].apply(StockInfoCollector.calc_initials).values,
                'concepts': [''] * n,
            })

            return result

        except Exception as e:
            logger.error(f"拉取 {date_str} 炸板数据失败: {e}")
            return pd.DataFrame()

    def fetch_broken_by_akshare(self, trade_date: str) -> pd.DataFrame:
        """akshare 获取炸板股池"""
        date_str = trade_date.replace('-', '')
        try:
            try:
                df = ak.stock_zt_pool_zbgc_em(date=date_str)
            except TypeError:
                df = ak.stock_zt_pool_zbgc_em()

            if df is None or df.empty:
                return pd.DataFrame()

            n = len(df)
            result = pd.DataFrame({
                'trade_date': [date_str] * n,
                'stock_code': df['代码'].apply(
                    lambda x: f"{str(x).zfill(6)}.{'SH' if str(x).startswith('6') else 'SZ'}"
                ).values,
                'stock_name': df['名称'].values,
                'prev_board_count': df['连板数'].values if '连板数' in df.columns else [1]*n,
                'first_seal_time': df['首次封板时间'].values if '首次封板时间' in df.columns else ['']*n,
                'open_times': df['炸板次数'].values if '炸板次数' in df.columns else [0]*n,
                'close_pct': df['涨跌幅'].values if '涨跌幅' in df.columns else [0]*n,
                'change_pct': df['涨跌幅'].values if '涨跌幅' in df.columns else [0]*n,
                'reason': [''] * n,
                'industry': [''] * n,
                'area': [''] * n,
                'initials': df['名称'].apply(StockInfoCollector.calc_initials).values,
                'concepts': [''] * n,
            })

            return result

        except Exception as e:
            logger.error(f"akshare拉取 {date_str} 炸板数据失败: {e}")
            return pd.DataFrame()

    # ==================== 全量历史拉取 ====================

    def fetch_history(self, start_date: str = None, end_date: str = None):
        """
        全量历史数据拉取，支持断点续传
        
        Args:
            start_date: 起始日期 '20210101'
            end_date: 结束日期，默认今天
        """
        start = start_date or DATA_START_DATE
        end = end_date or datetime.now().strftime('%Y%m%d')

        # 断点续传：检查上次同步位置
        last_sync = self.db.get_last_sync_date("limit_up")
        if last_sync:
            last_sync_compact = last_sync.replace('-', '')
            if last_sync_compact >= start:
                start = last_sync_compact
                logger.info(f"断点续传模式：从 {start} 继续")

        # 获取交易日列表
        trade_dates = self._get_trade_date_list(start, end)
        if not trade_dates:
            logger.warning("未获取到交易日列表，尝试生成工作日列表")
            trade_dates = self._generate_workdays(start, end)

        logger.info(f"开始拉取历史数据: {start} ~ {end}, 共 {len(trade_dates)} 个交易日")

        total_zt = 0
        total_broken = 0
        failed_dates = []

        for dt in tqdm(trade_dates, desc="采集进度"):
            try:
                # 拉取涨停: tushare为主
                zt_df = self.fetch_limit_up_by_tushare(dt)
                if not zt_df.empty:
                    inserted = self.db.insert_limit_up(zt_df)
                    total_zt += inserted

                # 拉取炸板
                broken_df = self.fetch_broken_by_tushare(dt)
                if not broken_df.empty:
                    inserted = self.db.insert_broken(broken_df)
                    total_broken += inserted

                # 更新同步状态
                self.db.update_sync_state("limit_up", dt, total_zt + total_broken)

                # 限速
                time.sleep(REQUEST_INTERVAL)

            except Exception as e:
                logger.error(f"{dt} 采集异常: {e}")
                failed_dates.append(dt)
                continue

        # 总结
        logger.info(f"历史数据采集完成: 涨停 {total_zt} 条, 断板 {total_broken} 条")
        if failed_dates:
            logger.warning(f"以下日期采集失败，需补拉: {failed_dates}")

    # ==================== 增量更新 ====================

    def incremental_update(self):
        """增量更新：从最后同步日期到今天"""
        last_date = self.db.get_last_sync_date("limit_up")
        today = datetime.now().strftime('%Y%m%d')

        if not last_date:
            logger.info("无历史同步记录，执行全量拉取")
            self.fetch_history()
            return

        last_compact = last_date.replace('-', '')
        if last_compact >= today:
            logger.info("数据已是最新，无需更新")
            return

        # 拉取缺失的交易日
        missing_dates = self._get_trade_date_list(last_compact, today)
        logger.info(f"增量更新: 需拉取 {len(missing_dates)} 个交易日")

        for dt in missing_dates:
            try:
                zt_df = self.fetch_limit_up_by_tushare(dt)
                if not zt_df.empty:
                    self.db.insert_limit_up(zt_df)

                broken_df = self.fetch_broken_by_tushare(dt)
                if not broken_df.empty:
                    self.db.insert_broken(broken_df)

                self.db.update_sync_state("limit_up", dt)
                time.sleep(REQUEST_INTERVAL)

            except Exception as e:
                logger.error(f"增量更新 {dt} 失败: {e}")
                continue

        logger.info("增量更新完成")

    # ==================== 辅助方法 ====================

    def _get_trade_date_list(self, start_date: str, end_date: str) -> list[str]:
        """获取指定区间的交易日列表"""
        try:
            if self._ts_pro:
                # 用tushare获取交易日历
                df = self._ts_pro.trade_cal(
                    exchange='SSE',
                    start_date=start_date,
                    end_date=end_date,
                    is_open='1'
                )
                if df is not None and not df.empty:
                    return df['cal_date'].tolist()
        except Exception as e:
            logger.warning(f"获取交易日历失败: {e}")

        # fallback: 尝试从已有数据推断，或用工作日列表
        return []

    def _generate_workdays(self, start_date: str, end_date: str) -> list[str]:
        """生成工作日列表（排除周末，不排除节假日）"""
        start = datetime.strptime(start_date, '%Y%m%d')
        end = datetime.strptime(end_date, '%Y%m%d')
        dates = []
        current = start
        while current <= end:
            if current.weekday() < 5:  # 周一到周五
                dates.append(current.strftime('%Y%m%d'))
            current += timedelta(days=1)
        return dates

    # ==================== 十大股东拉取 ====================

    def fetch_holders_for_stock(self, stock_code: str, period: str = None) -> pd.DataFrame:
        """
        拉取单只股票的十大股东
        
        Args:
            stock_code: 股票代码如 603960.SH
            period: 报告期如 20251231，默认最新
        """
        if not self._ts_pro:
            return pd.DataFrame()

        try:
            kwargs = {'ts_code': stock_code}
            if period:
                kwargs['period'] = period

            df = self._ts_pro.top10_holders(**kwargs)
            if df is None or df.empty:
                return pd.DataFrame()

            result = pd.DataFrame()
            result['stock_code'] = df['ts_code']
            result['ann_date'] = df.get('ann_date', '')
            result['end_date'] = df.get('end_date', '')
            result['holder_name'] = df['holder_name']
            result['hold_amount'] = df.get('hold_amount', 0)
            result['hold_ratio'] = df.get('hold_ratio', 0)
            result['hold_share_type'] = df.get('hold_share_type', '')
            # rank按持股占比排序赋值
            result['rank'] = range(1, len(result) + 1)

            return result

        except Exception as e:
            logger.debug(f"获取 {stock_code} 股东数据失败: {e}")
            return pd.DataFrame()

    def fetch_all_holders(self, stock_codes: list[str] = None, period: str = "20251231"):
        """
        批量拉取十大股东数据
        
        Args:
            stock_codes: 股票代码列表，None则从数据库取已有涨停股
            period: 报告期（季度末日期），如 20251231/20250930
        """
        if stock_codes is None:
            # 从涨停数据中提取所有出现过的股票
            df = self.db.conn.execute(
                "SELECT DISTINCT stock_code FROM limit_up_pool"
            ).df()
            stock_codes = df['stock_code'].tolist()

        logger.info(f"开始拉取 {len(stock_codes)} 只股票的十大股东 (报告期: {period})...")

        success = 0
        fail = 0

        for i, code in enumerate(tqdm(stock_codes, desc="股东采集")):
            try:
                holders_df = self.fetch_holders_for_stock(code, period)
                if not holders_df.empty:
                    self.db.insert_holders(holders_df)
                    success += 1
                else:
                    fail += 1

                # 限速: tushare每分钟约200次
                time.sleep(0.35)

            except Exception as e:
                logger.debug(f"{code} 股东拉取异常: {e}")
                fail += 1
                continue

            # 每500只打印进度
            if (i + 1) % 500 == 0:
                logger.info(f"股东采集进度: {i+1}/{len(stock_codes)}, "
                           f"成功{success}, 失败{fail}")

        logger.info(f"十大股东拉取完成: 成功 {success}, 失败 {fail}")

    def fetch_all_holders_multi_period(self, periods: list[str] = None):
        """
        多报告期拉取（覆盖历史变动）
        默认拉最近4个季度
        """
        if periods is None:
            # 自动生成最近4个季度末日期
            now = datetime.now()
            periods = []
            for q in range(4):
                # 季度末: 3/31, 6/30, 9/30, 12/31
                month_offsets = [(12, 31), (9, 30), (6, 30), (3, 31)]
                year = now.year
                idx = (now.month - 1) // 3 + q + 1  # 往前推
                real_idx = (4 - idx) % 4
                m, d = month_offsets[real_idx]
                if idx > 4:
                    year -= 1
                periods.append(f"{year}{m:02d}{d:02d}")
            # 简化: 直接取最近4个已知季度末
            periods = ["20250930", "20251231", "20260331", "20260630"]

        for period in periods:
            logger.info(f"=== 拉取报告期 {period} ===")
            self.fetch_all_holders(period=period)
