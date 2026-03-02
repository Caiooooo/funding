import csv
import sys
import os
from argparse import ArgumentParser


def dedupe_funding_csv(input_path, output_path, key_cols=(0, 1)):
    """去重 CSV：按 key_cols 指定的列索引（默认 symbol, fundingTime_ms）去重。

    只保留第一次出现的记录，保持原有顺序。处理大文件时内存中只保存键集合。
    """
    if not os.path.exists(input_path):
        raise FileNotFoundError(input_path)

    seen = set()
    total_in = 0
    total_out = 0

    with open(input_path, 'r', encoding='utf-8', newline='') as fin, \
         open(output_path, 'w', encoding='utf-8', newline='') as fout:
        reader = csv.reader(fin)
        writer = csv.writer(fout)

        header = next(reader, None)
        if header:
            writer.writerow(header)

        for row in reader:
            total_in += 1
            if not row:
                continue
            try:
                key = tuple(row[i] for i in key_cols)
            except Exception:
                # 行列不足则跳过
                continue

            if key in seen:
                continue
            seen.add(key)
            writer.writerow(row)
            total_out += 1

    return total_in, total_out


def main():
    p = ArgumentParser(description='去重 funding rates CSV（按 symbol + fundingTime_ms）')
    p.add_argument('input', nargs='?', default='funding_rates_last_year.csv')
    p.add_argument('output', nargs='?', default='funding_rates_last_year_dedup.csv')
    args = p.parse_args()

    inp = args.input
    out = args.output

    if os.path.abspath(inp) == os.path.abspath(out):
        # 不直接覆盖，先写临时文件再替换
        tmp = out + '.tmp'
    else:
        tmp = out

    print(f'从 {inp} 读取，去重后写入 {out}')
    total_in, total_out = dedupe_funding_csv(inp, tmp)

    if tmp != out:
        os.replace(tmp, out)

    print(f'完成。输入行数={total_in}, 输出去重后行数={total_out}')


if __name__ == '__main__':
    main()
