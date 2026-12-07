import argparse
import os
from datetime import timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from influxdb_client import InfluxDBClient
from influxdb_client.rest import ApiException
from urllib3.exceptions import HTTPError


BEIJING_TIME = timezone(timedelta(hours=8))


def main():
    parser = argparse.ArgumentParser(description="查询 InfluxDB 中的测试计数值")
    parser.add_argument("--minutes", type=int, default=1, help="要查询的最近分钟数")
    args = parser.parse_args()
    if not 1 <= args.minutes <= 60:
        parser.error("--minutes 请设置为 1 到 60")

    load_dotenv(Path(__file__).with_name(".env"))
    try:
        url = os.environ["INFLUX_URL"]
        org = os.environ["INFLUX_ORG"]
        bucket = os.environ["INFLUX_BUCKET"]
        token = os.environ["INFLUX_READ_TOKEN"]
    except KeyError as error:
        parser.error(f"请检查 .env 配置：缺少 {error}")
    if not token.strip():
        parser.error("请在本机 .env 中设置 INFLUX_READ_TOKEN")

    # Flux 从桶里筛出时间范围内的测试计数记录，Python 输出查询结果。
    flux = """
from(bucket: bucketName)
    |> range(start: windowStart)
    |> filter(fn: (r) => r._measurement == "test_counter" and r._field == "value")
    |> group()
    |> sort(columns: ["_time"])
"""
    try:
        with InfluxDBClient(url=url, token=token, org=org, timeout=3000) as database:
            records = database.query_api().query_stream(
                flux, params={"bucketName": bucket, "windowStart": -timedelta(minutes=args.minutes)}
            )
            count = 0
            for record in records:
                sampled_at = record.get_time().astimezone(BEIJING_TIME)
                print(sampled_at.isoformat(), record["source"], record["device_id"], record.get_value())
                count += 1
    except ApiException as error:
        parser.exit(1, f"查询失败，HTTP 状态：{error.status}\n")
    except (OSError, HTTPError) as error:
        parser.exit(1, f"查询连接失败：{type(error).__name__}\n")

    print(f"记录数：{count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
