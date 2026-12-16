"""环境验证脚本"""
import sys
print(f"Python: {sys.version}")

try:
    import duckdb
    print(f"duckdb: {duckdb.__version__}")
except ImportError as e:
    print(f"duckdb: FAIL - {e}")

try:
    import pandas
    print(f"pandas: {pandas.__version__}")
except ImportError as e:
    print(f"pandas: FAIL - {e}")

try:
    import tushare
    print(f"tushare: {tushare.__version__}")
except ImportError as e:
    print(f"tushare: FAIL - {e}")

try:
    import akshare
    print(f"akshare: {akshare.__version__}")
except ImportError as e:
    print(f"akshare: FAIL - {e}")

try:
    from pypinyin import lazy_pinyin
    result = lazy_pinyin("克来机电")
    print(f"pypinyin: OK ({result})")
except ImportError as e:
    print(f"pypinyin: FAIL - {e}")

try:
    import loguru
    print(f"loguru: OK")
except ImportError as e:
    print(f"loguru: FAIL - {e}")

print("\n=== 测试首字母计算 ===")
from pypinyin import lazy_pinyin, Style

def calc_initials(name):
    import re
    cleaned = re.sub(r'^[\*\s]*[Ss][Tt][\*\s]*', '', name)
    chinese_chars = re.findall(r'[\u4e00-\u9fff]', cleaned)
    if not chinese_chars:
        return name[:2].upper()
    take_count = min(2, len(chinese_chars))
    initials = ""
    for char in chinese_chars[:take_count]:
        py_list = lazy_pinyin(char, style=Style.NORMAL)
        if py_list and py_list[0]:
            initials += py_list[0][0].upper()
    return initials

test_cases = ["克来机电", "中基健康", "中视传媒", "真视通", "华慈股份", "锡华科技"]
for name in test_cases:
    print(f"  {name} -> {calc_initials(name)}")
