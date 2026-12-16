"""验证扩展后的属性向量定义"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.data.stock_info import StockInfoCollector

print("=" * 60)
print("  属性向量定义验证")
print("=" * 60)

# 1. 首字母 - 全字拆分
print("\n[1] 首字母全组合 (calc_full_initials):")
test_names = ["克来机电", "中基健康", "真视通", "日出东方", "锡华科技", "二六三"]
for name in test_names:
    initials = StockInfoCollector.calc_full_initials(name)
    print(f"  {name:6s} -> {initials}")

# 2. 名字关键字 - 多粒度
print("\n[2] 名字关键字 (extract_name_keywords):")
for name in ["日出东方", "克来机电", "华慈股份", "中兴商业"]:
    keywords = StockInfoCollector.extract_name_keywords(name)
    print(f"  {name:6s} -> {keywords}")

# 3. 代码数字指纹
print("\n[3] 代码数字套利关联 (code_digit_signature):")
test_codes = [
    ("600712", "奎照股份"),
    ("000721", "西安饮食"),
    ("002285", "世联行"),
    ("600825", "京能物业"),
    ("603960", "克来机电"),
    ("002559", "亚威股份"),
]
for code, name in test_codes:
    sig = StockInfoCollector.code_digit_signature(code)
    print(f"  {code}({name:4s}): 后3位={sig.get('digits_last3','')}, "
          f"集合={sig.get('digit_set_3','')}, 倒序={sig.get('reverse_3','')}")

# 验证关联
print("\n  [验证代码套利关联]:")
sig1 = StockInfoCollector.code_digit_signature("600712")
sig2 = StockInfoCollector.code_digit_signature("000721")
sig3 = StockInfoCollector.code_digit_signature("002285")
sig4 = StockInfoCollector.code_digit_signature("600825")
print(f"  600712 vs 000721: 集合相同? {sig1['digit_set_3'] == sig2['digit_set_3']}")
print(f"  002285 vs 600825: 集合相同? {sig3['digit_set_3'] == sig4['digit_set_3']}")

# 4. 汇总: 每只股票的完整特征向量
print("\n[4] 完整特征向量示例:")
print("  股票: 克来机电(603960)")
print(f"    主首字母: KL")
print(f"    全声母池: {StockInfoCollector.calc_full_initials('克来机电')}")
print(f"    关键字:   {StockInfoCollector.extract_name_keywords('克来机电')}")
print(f"    代码指纹: {StockInfoCollector.code_digit_signature('603960')}")
print(f"    地域:     上海")
print(f"    行业:     通用设备")
print(f"    概念:     [机器人, 工业4.0, ...]")
print(f"    连板:     9")
print(f"    市值:     小盘")
print(f"    封板时间: 09:35 (极早)")
print(f"    开板次数: 0 (一字)")
