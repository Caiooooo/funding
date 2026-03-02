import csv
import os
import requests
import time
from datetime import datetime, timedelta

BASE_URL = "https://fapi.binance.com"


def get_usdt_perpetual_symbols(session=None):
    """获取所有USDT永续合约交易对，使用给定 session 发请求"""
    if session is None:
        session = requests.Session()
    url = f"{BASE_URL}/fapi/v1/exchangeInfo"
    resp = session.get(url, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    symbols = [s['symbol'] for s in data['symbols'] if s.get('contractType') == 'PERPETUAL' and s.get('quoteAsset') == 'USDT']
    return symbols


def fetch_funding_rate_history(symbol, start_time_ms, end_time_ms, limit=1000, req_sleep=0.15, max_retries=3, session=None):
    """分页获取单个交易对在时间区间内的资金费率历史，返回按时间升序的记录列表。

    每条记录形如: {"symbol":..., "fundingRate":..., "fundingTime":..., "markPrice":...}
    """
    if session is None:
        session = requests.Session()
    url = f"{BASE_URL}/fapi/v1/fundingRate"
    all_items = []
    current_start = start_time_ms

    while current_start < end_time_ms:
        params = {
            'symbol': symbol,
            'startTime': int(current_start),
            'endTime': int(end_time_ms),
            'limit': limit,
        }

        for attempt in range(1, max_retries + 1):
            try:
                resp = session.get(url, params=params, timeout=10)
                resp.raise_for_status()
                data = resp.json()
                break
            except Exception as e:
                if attempt == max_retries:
                    raise
                time.sleep(1 * attempt)

        if not data:
            break

        # API 返回按资金时间升序
        all_items.extend(data)

        if len(data) < limit:
            break

        # 继续从最后一条的 fundingTime + 1ms 开始请求
        last_time = data[-1]['fundingTime']
        current_start = last_time + 1

        time.sleep(req_sleep)

    return all_items


def save_rows_to_csv(path, rows, write_header=False):
    existed = os.path.exists(path)
    mode = 'a' if existed else 'w'
    with open(path, mode, newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        if write_header and not existed:
            writer.writerow(['symbol', 'fundingTime_ms', 'fundingTime', 'fundingRate', 'markPrice'])
        for r in rows:
            ft_ms = int(r.get('fundingTime'))
            ft_iso = datetime.utcfromtimestamp(ft_ms / 1000.0).isoformat()
            writer.writerow([r.get('symbol'), ft_ms, ft_iso, r.get('fundingRate'), r.get('markPrice')])


def get_latest_time_from_csv(path):
    """从已有 CSV 中读取最大的 fundingTime_ms (以毫秒为单位)。返回 None 如果文件不存在或没有数据。"""
    if not os.path.exists(path):
        return None

    max_ms = None
    try:
        with open(path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.reader(f)
            header = next(reader, None)
            for row in reader:
                if not row:
                    continue
                # 假定第二列为 fundingTime_ms
                try:
                    ft_ms = int(row[1])
                except Exception:
                    continue
                if max_ms is None or ft_ms > max_ms:
                    max_ms = ft_ms
    except Exception:
        return None

    return max_ms


def get_latest_times_per_symbol(path):
    """从已有 CSV 中读取每个 symbol 的最大 fundingTime_ms，返回 dict {symbol: max_ms}。"""
    if not os.path.exists(path):
        return {}

    latest = {}
    try:
        with open(path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.reader(f)
            header = next(reader, None)
            for row in reader:
                if not row:
                    continue
                try:
                    sym = row[0]
                    ft_ms = int(row[1])
                except Exception:
                    continue
                if sym not in latest or ft_ms > latest[sym]:
                    latest[sym] = ft_ms
    except Exception:
        return {}

    return latest


def main(output_csv='funding_rates_last_year.csv', per_request_sleep=0.15, per_symbol_sleep=0.2, test_limit_symbols=None):
    # 时间范围默认：近一年。若已有 CSV，则对每个 symbol 从该 symbol 的最新时间继续抓取
    end_dt = datetime.utcnow()
    end_ms = int(end_dt.timestamp() * 1000)

    default_start_dt = end_dt - timedelta(days=365)
    default_start_ms = int(default_start_dt.timestamp() * 1000)

    # 读取每个 symbol 在 CSV 中的最新 fundingTime
    latest_per_symbol = get_latest_times_per_symbol(output_csv)
    if latest_per_symbol:
        print(f"检测到已有 CSV，针对已存在的 symbol 将分别恢复起始时间（逐个显示）")

    symbols = get_usdt_perpetual_symbols()
    if test_limit_symbols:
        symbols = symbols[:test_limit_symbols]

    print(f"将抓取{len(symbols)}个交易对，默认时间范围从 {default_start_dt.isoformat()} 到 {end_dt.isoformat()}，结果保存到 {output_csv}")

    # 写入表头
    save_rows_to_csv(output_csv, [], write_header=True)

    for i, sym in enumerate(symbols, 1):
        try:
            # 每个 symbol 可能有自己的恢复起始时间
            sym_latest = latest_per_symbol.get(sym)
            if sym_latest:
                sym_start_ms = int(sym_latest) + 1
                sym_start_dt = datetime.utcfromtimestamp(sym_start_ms / 1000.0)
                print(f"[{i}/{len(symbols)}] 抓取 {sym} ... 恢复起始 {sym_start_dt.isoformat()}")
                # 如果起始恢复时间大于阈值则跳过（用户指定）
                if sym_start_ms > 1772323200005:
                    print(f"  恢复起始时间 {sym_start_dt.isoformat()} 大于阈值 1772323200005，跳过 {sym}")
                    continue
            else:
                sym_start_ms = default_start_ms
                print(f"[{i}/{len(symbols)}] 抓取 {sym} ... 使用默认起始 {default_start_dt.date()}")

            if sym_start_ms >= end_ms:
                print("  已是最新，无需抓取")
                continue

            rows = fetch_funding_rate_history(sym, sym_start_ms, end_ms, req_sleep=per_request_sleep)
            if rows:
                save_rows_to_csv(output_csv, rows, write_header=False)
                print(f"  写入 {len(rows)} 条记录")
            else:
                print("  无数据")
        except Exception as e:
            print(f"  失败: {e}")

        time.sleep(per_symbol_sleep)


if __name__ == '__main__':
    # 默认行为：完整抓取并保存（网络受限或测试时可传 test_limit_symbols 非空）
    main()