# Modbus 测试计数采集器

从公网测试服务按秒读一个变化的整数，加上采集时间，写进本机
Docker 容器里的 InfluxDB 2.x。桶保留期限为一小时。

```text
公网测试服务 → PyModbus → Python 加北京时间
                         → InfluxDB 写入 → query.py 查询历史
```

## 数据源

| 项目 | 值 |
|---|---|
| 服务器 | `45.8.248.56:502` |
| 设备 ID | `1` |
| 功能 | 读输入寄存器，功能码 04 |
| 协议地址、读取数量 | `1`、`1` |
| 类型、换算 | UINT16，原样保存，无单位 |
| 正常采集间隔 | 1 秒 |

[Pult.Online 测试寄存器说明](https://modbus.pult.online/en.html)

## 文件和依赖

| 文件 | 用途 |
|---|---|
| `requirements.txt` | 固定直接安装的 Python 库版本。PyModbus 读取设备，InfluxDB 客户端写入和查询，python-dotenv 加载本机配置 |
| `compose.yaml` | 启动 InfluxDB，将端口绑定到本机回环地址，用 Docker 卷保存数据和配置 |
| `.env.example` | 连接参数示例，Token 留空 |
| `.gitignore` | 忽略本机的 `.env`、虚拟环境和 Python 缓存 |
| `collector.py` | 单次读取、单次写入或持续采集 |
| `query.py` | 用 Flux 按时间查记录，独立检验数据是否已经入库 |

## 在 Windows 上启动

在项目目录打开 PowerShell，先启动 Docker Desktop，再运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d
```

打开 [本机 InfluxDB](http://localhost:8086)。首次启动时创建管理员、组织
`demo` 和桶 `modbus_demo`。在桶设置中将数据保留期限设为一小时。
在 API Tokens 页面创建两枚自定义 Token，一枚只有这个桶的写权限，
另一枚只有这个桶的读权限。分别填进本机 `.env` 的
`INFLUX_TOKEN` 和 `INFLUX_READ_TOKEN`。如果组织或桶改名，同步修改
`INFLUX_ORG` 和 `INFLUX_BUCKET`。

这台电脑的数据库已初始化。当前本机 `.env` 中的 `INFLUX_ADMIN_USER`
和 `INFLUX_ADMIN_PASSWORD` 用于登录网页。采集和查询各自用自己的 Token。
`.env` 里的管理员 Token 只用于本机初始化和管理。

## 从一次采集到持续运行

```powershell
# 只发一次设备读取请求，终端应出现计数值和时间
.\.venv\Scripts\python.exe -X utf8 collector.py --read-only

# 读一次并写进桶，再独立查询
.\.venv\Scripts\python.exe -X utf8 collector.py --once
.\.venv\Scripts\python.exe -X utf8 query.py --minutes 1

# 尝试采集 60 次，然后自动退出
.\.venv\Scripts\python.exe -X utf8 collector.py --samples 60
.\.venv\Scripts\python.exe -X utf8 query.py --minutes 2

# 持续采集，Ctrl+C 退出
.\.venv\Scripts\python.exe -X utf8 collector.py
```

数据库里的 measurement 是 `test_counter`，字段 `value` 保存原始整数。
`source`、`device_id`、`register` 是标签。Python 收到有效回复时记录北京时间，
并把带 `+08:00` 的时间保存在 `beijing_time` 字段。InfluxDB 使用 Unix 时间戳
索引同一个采集时刻，原始表里的 `_time` 通常显示为 UTC。
查询脚本统一以北京时间打印新旧记录，以及来源、设备 ID 和计数值。

读取失败会记录日志，下一轮重新尝试连接。写入失败也会记日志并继续下一轮。
失败的样本会留下缺口，第一版不缓存补写。单次和指定次数模式发生失败时
会返回非零退出码，便于核对试采结果。

运行 `docker compose stop` 可以停止数据库，数据保存在 Docker 卷里。
