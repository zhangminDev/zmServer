"""
个股属性采集模块
- 获取股票基本信息（地域、行业、板块）
- 计算拼音首字母
- 提取名字关键字
"""
from __future__ import annotations

import re
import time
from typing import Optional

import akshare as ak
import pandas as pd
from loguru import logger
from pypinyin import lazy_pinyin, Style

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config import REQUEST_INTERVAL, MAX_RETRIES, RETRY_DELAY
from src.data.db import DatabaseManager

# ============ 名称去噪词典 ============
# 强通用词: 静默剥除(纯公司形式后缀, 无区分度)
STRONG_NOISE = {'股份', '集团', '控股', '公司', '有限', '实业', '科技'}
# 弱行业词: 不自动剥, 仅标记 weak_suffix, 关联时提醒用户确认
WEAK_INDUSTRY = {
    '发展', '电子', '机电', '信息', '医药', '生物', '化工', '化学',
    '材料', '装备', '智能', '网络', '通信', '电器', '电源', '机械', '设备',
    '建筑', '建材', '重工', '轻工', '纺织', '食品', '农业', '能源', '环保',
    '传媒', '文化', '物流', '贸易', '商业', '地产', '证券', '银行', '保险',
}


class StockInfoCollector:
    """个股属性数据采集"""

    def __init__(self, db: DatabaseManager):
        self.db = db
        self._stock_list_cache: Optional[pd.DataFrame] = None

    # ==================== 首字母计算 ====================

    @staticmethod
    def calc_initials(name: str) -> str:
        """
        计算股票名称每个汉字的声母串（主索引匹配）

        规则:
        - 去掉ST/*ST/退市等前缀
        - 每个汉字各取一个声母, 拼成完整串
        - 数字/字母忽略

        示例:
            克来机电 → KLJD
            中基健康 → ZJJK
            真视通   → ZST
            宁德时代 → NDSD
        """
        # 清理前缀
        cleaned = re.sub(r'^[\*\s]*[Ss][Tt][\*\s]*', '', name)
        cleaned = re.sub(r'^退市', '', cleaned)
        # 只保留中文和字母
        cleaned = re.sub(r'[^\u4e00-\u9fff\w]', '', cleaned)

        if not cleaned:
            return ""

        # 提取汉字部分
        chinese_chars = re.findall(r'[\u4e00-\u9fff]', cleaned)

        if not chinese_chars:
            # 纯英文/数字名称，取字母大写
            return re.sub(r'\W', '', cleaned).upper()

        # 每个汉字的声母拼接
        initials = ""
        for char in chinese_chars:
            try:
                py_list = lazy_pinyin(char, style=Style.NORMAL)
                if py_list and py_list[0]:
                    initials += py_list[0][0].upper()
            except Exception:
                pass

        return initials

    @staticmethod
    def calc_full_initials(name: str) -> list[str]:
        """
        计算股票名称每个字的声母，返回所有可匹配的声母列表
        
        示例:
            克来机电 → ['K', 'L', 'J', 'D', 'KL', 'LJ', 'JD', 'KLJ', 'LJD', 'KLJD']
        
        Returns:
            所有单字母 + 组合形式，用于集合匹配
        """
        cleaned = re.sub(r'^[\*\s]*[Ss][Tt][\*\s]*', '', name)
        cleaned = re.sub(r'^退市', '', cleaned)
        chinese_chars = re.findall(r'[\u4e00-\u9fff]', cleaned)

        if not chinese_chars:
            return [name[:2].upper()]

        # 获取每个字的声母
        char_initials = []
        for char in chinese_chars:
            try:
                py_list = lazy_pinyin(char, style=Style.NORMAL)
                if py_list and py_list[0]:
                    char_initials.append(py_list[0][0].upper())
            except Exception:
                pass

        if not char_initials:
            return []

        # 生成所有连续子序列（单字母 + 2字母组合 + 3字母组合 + 全串）
        results = []
        n = len(char_initials)
        for length in range(1, n + 1):
            for start in range(n - length + 1):
                combo = ''.join(char_initials[start:start + length])
                results.append(combo)

        return results

    @staticmethod
    def calc_full_pinyin(name: str) -> str:
        """计算完整拼音首字母串（每个字的声母）"""
        cleaned = re.sub(r'^[\*\s]*[Ss][Tt][\*\s]*', '', name)
        chinese_chars = re.findall(r'[\u4e00-\u9fff]', cleaned)
        result = ""
        for char in chinese_chars:
            try:
                py_list = lazy_pinyin(char, style=Style.NORMAL)
                if py_list and py_list[0]:
                    result += py_list[0][0].upper()
            except Exception:
                pass
        return result

    @staticmethod
    def calc_name_core(name: str) -> tuple[str, str]:
        """
        计算股票名称的核心词(剥离尾部强通用词), 并检测是否残留弱行业词

        策略:
        - 强通用词(股份/集团/控股...) 静默剥除
        - 弱行业词(科技/发展/电子...) 不剥, 仅返回作提醒
        - 剥到剩余不足2字则停

        示例:
            首开股份   -> ('首开', '')
            顺控发展   -> ('顺控发展', '发展')   # 发展是弱词, 不剥, 待确认
            华东科技   -> ('华东科技', '科技')
            万业企业   -> ('万业企业', '')
        Returns:
            (name_core, weak_suffix)  weak_suffix='' 表示无弱词
        """
        cleaned = re.sub(r'^[\*\s]*[Ss][Tt][\*\s]*', '', name)
        cleaned = re.sub(r'^退市', '', cleaned)
        chinese_chars = re.findall(r'[\u4e00-\u9fff]', cleaned)
        s = ''.join(chinese_chars)

        # 迭代剥尾部强通用词
        changed = True
        while changed and len(s) > 2:
            changed = False
            for w in STRONG_NOISE:
                if len(s) - len(w) >= 2 and s.endswith(w):
                    s = s[:-len(w)]
                    changed = True

        # 检测尾部弱行业词(不剥)
        weak = ''
        for w in WEAK_INDUSTRY:
            if s.endswith(w) and len(s) > len(w):
                weak = w
                break
        return s, weak

    @classmethod
    def calc_initials_core(cls, name: str) -> tuple[str, str]:
        """核心词声母(剥强词后) + 弱词标记。顺控发展 -> ('SKFZ','发展')"""
        core, weak = cls.calc_name_core(name)
        return cls.calc_initials(core), weak

    @staticmethod
    def extract_name_keywords(name: str) -> list[str]:
        """
        提取股票名称中的关键字词（多粒度）
        
        规则:
        - 每个汉字单独作为候选关键字
        - 二字组合（如"东方""日出"）
        - 过滤掉无区分度的字（如"股""份""公""司"）
        
        示例:
            日出东方 → ['日', '出', '东', '方', '日出', '东方']
            克来机电 → ['克', '来', '机', '电', '机电']
        """
        # 过滤无区分度的通用字
        noise_chars = set('股份集团公司有限责任')
        noise_words = {'股份', '集团', '控股', '公司', '有限'}

        cleaned = re.sub(r'^[\*\s]*[Ss][Tt][\*\s]*', '', name)
        cleaned = re.sub(r'^退市', '', cleaned)
        chinese_chars = re.findall(r'[\u4e00-\u9fff]', cleaned)

        if not chinese_chars:
            return []

        keywords = []

        # 单字关键字（过滤噪声字）
        for char in chinese_chars:
            if char not in noise_chars:
                keywords.append(char)

        # 二字组合关键字
        for i in range(len(chinese_chars) - 1):
            bigram = chinese_chars[i] + chinese_chars[i + 1]
            if bigram not in noise_words:
                # 检查是否至少有一个有意义的字
                if chinese_chars[i] not in noise_chars or chinese_chars[i + 1] not in noise_chars:
                    keywords.append(bigram)

        return keywords

    @staticmethod
    def code_digit_signature(stock_code: str) -> dict:
        """
        提取股票代码的数字指纹，用于“代码套利”关联识别
        
        规则:
        - 600712 → 后3位 "712" → 数字集合 {1,2,7}
        - 000721 → 后3位 "721" → 数字集合 {1,2,7}  ← 同集合! 自动关联
        - 002285 → 后3位 "285" → 数字集合 {2,5,8}
        - 600825 → 后3位 "825" → 数字集合 {2,5,8}  ← 同集合!
        
        Returns:
            {
                'digits_last3': '712',        # 后3位原始
                'digit_set': '127',           # 排序后的数字集合(用作匹配key)
                'digit_set_4': '127X',        # 后4位集合
                'reverse': '217',             # 倒序
                'all_digits': '600712',       # 所有数字
            }
        """
        # 提取纯数字
        digits = re.sub(r'\D', '', stock_code)
        if len(digits) < 3:
            return {}

        last3 = digits[-3:]
        last4 = digits[-4:] if len(digits) >= 4 else digits

        # 数字集合（排序去重，用作匹配key）
        digit_set_3 = ''.join(sorted(set(last3)))  # e.g. "127"
        digit_set_4 = ''.join(sorted(set(last4)))  # e.g. "0127"

        return {
            'digits_last3': last3,
            'digit_set_3': digit_set_3,   # 核心匹配字段
            'digit_set_4': digit_set_4,
            'reverse_3': last3[::-1],     # 倒序 712→217
            'all_digits': digits,
        }

    # ==================== 数据采集 ====================

    def get_all_stocks(self) -> pd.DataFrame:
        """获取全部A股列表"""
        if self._stock_list_cache is not None:
            return self._stock_list_cache

        logger.info("正在获取A股全部股票列表...")
        try:
            # akshare获取股票列表（含代码和名称）
            df = ak.stock_info_a_code_name()
            # 列名: code, name
            self._stock_list_cache = df
            logger.info(f"获取到 {len(df)} 只股票")
            return df
        except Exception as e:
            logger.error(f"获取股票列表失败: {e}")
            # fallback: 尝试用东方财富
            try:
                df = ak.stock_zh_a_spot_em()
                result = df[['代码', '名称']].rename(columns={'代码': 'code', '名称': 'name'})
                self._stock_list_cache = result
                return result
            except Exception as e2:
                logger.error(f"备用方式也失败: {e2}")
                return pd.DataFrame(columns=['code', 'name'])

    def fetch_stock_basic_info(self, code: str) -> dict:
        """
        获取单只股票的基本信息（地域、行业）
        通过 akshare 的个股信息接口
        """
        info = {
            'stock_code': code,
            'area_province': '',
            'area_city': '',
            'industry_l1': '',
            'industry_l2': '',
            'board_type': '',
        }

        for attempt in range(MAX_RETRIES):
            try:
                # 东方财富个股信息
                df = ak.stock_individual_info_em(symbol=code.split('.')[0])
                if df is not None and not df.empty:
                    info_dict = dict(zip(df['item'], df['value']))
                    info['area_province'] = str(info_dict.get('行业', ''))
                    # akshare个股信息字段可能变动，按实际返回做映射
                    if '所在地级市' in info_dict:
                        info['area_city'] = str(info_dict['所在地级市'])
                    if '所属板块' in info_dict:
                        info['board_type'] = str(info_dict['所属板块'])
                break
            except Exception as e:
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAY)
                else:
                    logger.debug(f"获取 {code} 基本信息失败: {e}")

        # 根据代码前缀判断板块类型
        code_num = code.split('.')[0]
        if not info['board_type']:
            if code_num.startswith('688'):
                info['board_type'] = '科创板'
            elif code_num.startswith('300') or code_num.startswith('301'):
                info['board_type'] = '创业板'
            elif code_num.startswith('8') or code_num.startswith('4'):
                info['board_type'] = '北交所'
            elif code_num.startswith('60'):
                info['board_type'] = '沪市主板'
            else:
                info['board_type'] = '深市主板'

        return info

    def get_industry_area_map(self) -> pd.DataFrame:
        """
        批量获取所有股票的行业和地域信息（从板块接口）
        比逐只查询效率高得多
        """
        logger.info("正在批量获取行业分类...")
        try:
            # 获取东方财富行业板块成分
            industry_df = ak.stock_board_industry_name_em()
            area_df = ak.stock_board_concept_name_em()  # 概念
            return industry_df
        except Exception as e:
            logger.error(f"批量行业获取失败: {e}")
            return pd.DataFrame()

    def batch_update_stock_info(self, stock_list: Optional[pd.DataFrame] = None):
        """
        批量更新所有股票的属性信息
        优先用tushare一次性拉，fallback到akshare逐只拉
        """
        if stock_list is None:
            stock_list = self.get_all_stocks()

        if stock_list.empty:
            logger.error("股票列表为空，无法更新")
            return

        logger.info(f"开始批量更新 {len(stock_list)} 只股票的属性信息...")

        results = []
        for idx, row in stock_list.iterrows():
            code = str(row['code'])
            name = str(row['name'])

            # 计算代码后缀
            if code.startswith('6'):
                full_code = f"{code}.SH"
            elif code.startswith('8') or code.startswith('4'):
                full_code = f"{code}.BJ"
            else:
                full_code = f"{code}.SZ"

            record = {
                'stock_code': full_code,
                'stock_name': name,
                'initials': self.calc_initials(name),
                'name_keywords': ','.join(self.extract_name_keywords(name)),
                'area_province': '',
                'area_city': '',
                'industry_l1': '',
                'industry_l2': '',
                'concepts': '',
                'board_type': '',
                'list_date': None,
                'float_mv': None,
            }
            results.append(record)

            # 每100只打一次进度
            if (idx + 1) % 100 == 0:
                logger.info(f"属性计算进度: {idx + 1}/{len(stock_list)}")

        # 先写入基础属性（首字母、关键字）
        df = pd.DataFrame(results)
        self.db.upsert_stock_info(df)
        logger.info("基础属性（首字母/关键字）更新完成，行业/地域需补充")

        # TODO: 补充行业、地域信息（通过tushare或东方财富板块接口）
        # 这部分放在 collector.py 中通过 tushare 批量拉取

    def supplement_industry_area(self):
        """
        用 akshare 的行业板块接口补充行业和地域信息
        """
        logger.info("正在补充行业分类信息...")

        # 获取行业板块列表及其成分股
        try:
            industry_boards = ak.stock_board_industry_name_em()
            if industry_boards is None or industry_boards.empty:
                logger.warning("行业板块列表为空")
                return

            for _, board_row in industry_boards.iterrows():
                board_name = str(board_row['板块名称'])
                try:
                    constituents = ak.stock_board_industry_cons_em(symbol=board_name)
                    if constituents is not None and not constituents.empty:
                        codes = ['{}.{}'.format(
                            str(c).zfill(6),
                            'SH' if str(c).startswith('6') else 'SZ'
                        ) for c in constituents['代码'].tolist()]

                        # 批量更新这些股票的 industry_l1
                        for code in codes:
                            self.db.conn.execute(
                                "UPDATE stock_info SET industry_l1 = ? WHERE stock_code = ?",
                                [board_name, code]
                            )
                    time.sleep(0.2)  # 限速
                except Exception as e:
                    logger.debug(f"获取板块 {board_name} 成分股失败: {e}")
                    continue

        except Exception as e:
            logger.error(f"行业信息补充失败: {e}")

        logger.info("行业分类补充完成")

    def supplement_area(self):
        """
        用地域板块接口补充地域信息
        """
        logger.info("正在补充地域信息...")
        try:
            area_boards = ak.stock_board_area_name_em()
            if area_boards is not None and not area_boards.empty:
                for _, row in area_boards.iterrows():
                    area_name = str(row['板块名称'])
                    try:
                        constituents = ak.stock_board_area_cons_em(symbol=area_name)
                        if constituents is not None and not constituents.empty:
                            for code_raw in constituents['代码'].tolist():
                                code = str(code_raw).zfill(6)
                                full_code = f"{code}.{'SH' if code.startswith('6') else 'SZ'}"
                                self.db.conn.execute(
                                    "UPDATE stock_info SET area_province = ? WHERE stock_code = ?",
                                    [area_name, full_code]
                                )
                        time.sleep(0.2)
                    except Exception:
                        continue
        except Exception as e:
            logger.error(f"地域信息补充失败: {e}")

        logger.info("地域信息补充完成")
