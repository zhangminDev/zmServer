import json
cnt = withp = 0
sample = None
for line in open('D:/workspace/zmServer/data_store/corpus/corpus.jsonl', encoding='utf-8'):
    d = json.loads(line); cnt += 1
    if d.get('posts'):
        withp += 1
        if sample is None and d['author'] == '延边刺客':
            sample = d
print('总样本', cnt, ' 含主贴样本', withp)
if sample:
    print('--- 延边含主贴样例 ---')
    print(sample['text'][:900])
