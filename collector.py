import argparse
import logging
import math
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS
from influxdb_client.rest import ApiException
from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException
from urllib3.exceptions import HTTPError


BEIJING_TIME = timezone(timedelta(hours=8))


def read_sample(client, address, device_id):
    # 此采集点是 UINT16，读取一个输入寄存器即可得到原始计数。
    if not client.connected and not client.connect():
        raise ConnectionError("无法连接 Modbus 测试服务器")
    response = client.read_input_registers(address, count=1, device_id=device_id)
    if response.isError():
        raise RuntimeError(f"读取寄存器失败：{response}")
    return datetime.now(BEIJING_TIME), response.registers[0]


def write_sample(writer, bucket, source, device_id, address, sampled_at, value):
    # 保留北京时间文本，系统时间戳和文本表示同一次采样。
    point = (
        Point("test_counter")
        .tag("source", source)
        .tag("device_id", str(device_id))
        .tag("register", str(address))
        .field("value", value)
        .field("beijing_time", sampled_at.isoformat())
        .time(sampled_at)
    )
    writer.write(bucket=bucket, record=point)


def collect_once(client, address, device_id, writer=None, bucket=None, source=None):
    try:
        sampled_at, value = read_sample(client, address, device_id)
    except (OSError, ModbusException, RuntimeError) as error:
        client.close()
        logging.error("采集失败：%s", error)
        return False

    logging.info("采集成功 时间=%s 原始值=%d", sampled_at.isoformat(), value)
    if writer is None:
        return True

    try:
        write_sample(writer, bucket, source, device_id, address, sampled_at, value)
    except ApiException as error:
        logging.error("写入失败 HTTP 状态=%s 时间=%s", error.status, sampled_at.isoformat())
        return False
    except (OSError, HTTPError) as error:
        logging.error("写入连接失败 %s 时间=%s", type(error).__name__, sampled_at.isoformat())
        return False

    logging.info("写入成功 桶=%s", bucket)
    return True


def main():
    parser = argparse.ArgumentParser(description="采集公网测试计数值")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--read-only", action="store_true", help="读取一次并打印")
    mode.add_argument("--once", action="store_true", help="读取并写入一次")
    mode.add_argument("--samples", type=int, help="执行指定次数的采集尝试")
    args = parser.parse_args()
    if args.samples is not None and args.samples < 1:
        parser.error("--samples 必须至少为 1")

    load_dotenv(Path(__file__).with_name(".env"))
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        host = os.environ["MODBUS_HOST"]
        port = int(os.environ["MODBUS_PORT"])
        address = int(os.environ["MODBUS_REGISTER_ADDRESS"])
        device_id = int(os.environ["MODBUS_DEVICE_ID"])
        interval = float(os.getenv("POLL_INTERVAL_SECONDS", "1"))
        if not math.isfinite(interval) or interval <= 0:
            parser.error("POLL_INTERVAL_SECONDS 必须是正数")
        if not args.read_only:
            url = os.environ["INFLUX_URL"]
            org = os.environ["INFLUX_ORG"]
            bucket = os.environ["INFLUX_BUCKET"]
            token = os.environ["INFLUX_TOKEN"]
            if not token.strip():
                parser.error("请在本机 .env 中设置 INFLUX_TOKEN")
    except (KeyError, ValueError) as error:
        parser.error(f"请检查 .env 配置：{error}")

    client = ModbusTcpClient(host, port=port, timeout=3, retries=0)
    try:
        if args.read_only:
            return 0 if collect_once(client, address, device_id) else 1

        with InfluxDBClient(url=url, token=token, org=org, timeout=3000) as database:
            writer = database.write_api(write_options=SYNCHRONOUS)
            limit = 1 if args.once else args.samples
            attempts = 0
            failures = 0
            while limit is None or attempts < limit:
                started_at = time.monotonic()
                if not collect_once(client, address, device_id, writer, bucket, host):
                    failures += 1
                attempts += 1
                if limit is None or attempts < limit:
                    time.sleep(max(0, started_at + interval - time.monotonic()))
            logging.info("采集结束 尝试=%d 失败=%d", attempts, failures)
            return 1 if failures else 0
    except KeyboardInterrupt:
        logging.info("已停止采集")
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
