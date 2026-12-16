"""读取 pipeline2.log 并打印所有步骤产出"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
with open('D:/workspace/zmServer/logs/pipeline2.log', 'r', encoding='utf-8') as f:
    print(f.read())
