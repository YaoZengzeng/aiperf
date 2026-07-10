# AIPerf 编译安装与 HTTP 429 重试功能使用说明

本文档说明如何从源码**编译/安装 `aiperf` 命令行二进制**，以及如何使用新增的
**HTTP 429（Too Many Requests）请求重试**功能。

---

## 1. 环境要求

- Python `>=3.10, <3.14`
- Linux / macOS（Windows 亦可，但下文以 Linux 为例）
- 推荐使用 [`uv`](https://docs.astral.sh/uv/) 管理虚拟环境（项目默认工具），也可以用标准
  `venv` + `pip`。

---

## 2. 编译并安装 `aiperf` 二进制

`aiperf` 是一个 Python 包，安装后会在虚拟环境的 `bin/` 目录生成一个名为
`aiperf` 的可执行入口（即“二进制”）。有三种方式：

### 方式 A：一键开发安装（最简单，推荐快速试用）

使用项目自带的 Makefile，会自动安装 `uv`、创建虚拟环境，并以可编辑模式安装
`aiperf` 和 mock server：

```bash
make first-time-setup   # 仅首次:安装 uv 并创建 .venv 虚拟环境
make install            # 可编辑模式安装 aiperf + mock server
```

安装完成后激活虚拟环境即可使用：

```bash
source .venv/bin/activate
aiperf --version
```

### 方式 B：用 `uv` 手动安装

```bash
uv venv --python 3.10          # 创建虚拟环境 .venv
source .venv/bin/activate
uv pip install -e ".[dev]"     # 可编辑安装(含开发依赖)
# 如需 429 演示,再装 mock server:
uv pip install -e "tests/aiperf_mock_server[dev]"
```

### 方式 C：编译 wheel 并安装（生成可分发的二进制包）

如果你想构建一个独立的 wheel 包并安装到任意环境：

```bash
# 1) 构建 wheel(任选其一)
uv build --wheel --out-dir dist           # 使用 uv
# 或:
python -m pip install build && python -m build --wheel --outdir dist

# 2) 安装构建出的 wheel 到目标环境
python3 -m venv /opt/aiperf-venv
/opt/aiperf-venv/bin/pip install dist/aiperf-*.whl

# 3) aiperf 二进制位于:
/opt/aiperf-venv/bin/aiperf --version
```

> 提示：`aiperf` 入口点定义在 `pyproject.toml` 的 `[project.scripts]`
> （`aiperf = "aiperf.cli:app"`）。安装 wheel 后，pip 会自动在 `bin/` 下生成
> `aiperf` 可执行文件。

### 方式 D：使用 Docker 镜像

仓库根目录提供了 `Dockerfile`，内部以 `uv build --wheel` 编译并安装：

```bash
make docker          # 构建镜像
make docker-run args="profile --help"
```

---

## 3. 验证安装

```bash
aiperf --version
aiperf profile --help | grep -E "max-retries|retry-delay|retry-max-delay"
```

若能看到 `--max-retries` 等参数，说明重试功能已编译进二进制。

---

## 4. 使用 HTTP 429 重试功能

默认情况下 `aiperf` 对每个请求只发送一次，服务器返回 429 即记为失败。开启重试后，
被限流（429）的请求会按指数退避自动重试；**重试成功的请求会照常计入正常的延迟、
TTFT、吞吐等统计**，最终报告中还会显示重试总次数。

### 相关参数

| 参数                | 默认值 | 说明                                                                        |
| ------------------- | ------ | --------------------------------------------------------------------------- |
| `--max-retries`     | `0`    | 429 的最大重试次数。`0` 表示关闭重试（原行为）。                            |
| `--retry-delay`     | `1.0`  | 退避基准秒数，第 n 次重试前等待 `retry-delay * 2^(n-1)`。                   |
| `--retry-max-delay` | `60.0` | 退避上限秒数。若服务器返回 `Retry-After` 头则优先采用（同样受此上限约束）。 |

只对 **HTTP 429** 重试；成功响应、其他 4xx/5xx、网络错误、客户端取消都**不会**重试。
保留的记录只反映**最后一次成功尝试**，因此退避等待不会污染延迟/TTFT 统计。

---

## 5. 快速演示（用内置 mock server 模拟 429）

内置 mock server 新增了 `--rate-limit-rate`（0-100）参数，可按比例随机返回
HTTP 429，便于端到端观察重试效果。

**终端 1：启动会随机返回约 50% 429 的 mock server**

```bash
aiperf-mock-server --rate-limit-rate 50 --random-seed 42
```

**终端 2：开启重试运行基准测试**

```bash
aiperf profile \
    --model test-model \
    --url http://localhost:8000 \
    --endpoint-type chat \
    --request-count 50 \
    --concurrency 5 \
    --max-retries 5 \
    --retry-delay 0.01 \
    --retry-max-delay 0.1
```

### 预期结果

报告表格中会出现 **Retry Count** 一行，同时延迟/吞吐等指标包含了被限流后重试成功的请求：

```
                       NVIDIA AIPerf | LLM Metrics
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━┳━━━┓
┃                        Metric ┃      avg ┃      min ┃      max ┃...┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━╇━━━┩
│          Request Latency (ms) │ 2,712.85 │ 2,126.36 │ 3,461.53 │...│  # 含重试成功的请求
│      Request Count (requests) │    50.00 │      N/A │      N/A │...│
│           Retry Count (count) │    53.00 │      N/A │      N/A │...│  # 重试总次数
└───────────────────────────────┴──────────┴──────────┴──────────┴───┘
```

紧接着会**单独列出两张重试统计表**：一张 **Retry Summary**（重试汇总）和一张
**Retry Distribution**（重试分布）：

```
             NVIDIA AIPerf | Retry Summary
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━┓
┃                            Metric ┃            Value ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━┩
│                     Total Retries │               44 │  # 总共重试了多少次
│                  Requests Retried │ 21 of 49 (42.9%) │  # 多少个请求被重试过(占比)
│      Max Retries (single request) │                5 │  # 单个请求最多重试几次
│ Avg Retries (per retried request) │             2.10 │  # 被重试请求的平均重试次数
└───────────────────────────────────┴──────────────────┘
 NVIDIA AIPerf | Retry Distribution
┏━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━┓
┃ Retries ┃ Requests ┃ % of Retried ┃
┡━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━┩
│       1 │        9 │        42.9% │  # 重试 1 次的请求有 9 个
│       2 │        5 │        23.8% │  # 重试 2 次的请求有 5 个
│       3 │        4 │        19.0% │
│       4 │        2 │         9.5% │
│       5 │        1 │         4.8% │  # 重试 5 次(用满)的请求有 1 个
└─────────┴──────────┴──────────────┘
```

> 说明：
> - **Retry Count** 仅在 `--max-retries > 0` 时显示。
> - **Retry Summary / Retry Distribution** 两张表仅在 `--max-retries > 0` 且
>   至少有一个请求被重试过时才显示。
> - **Retry Distribution** 只统计实际被重试（重试次数 ≥ 1）的请求；首次即成功的
>   请求不计入分布。
> - 同样的统计也会写入 `profile_export_aiperf.json` 的 `retry_stats` 字段，
>   方便脚本读取（含 `total_retries`、`retried_requests`、`max_retries`、`histogram`）。
> - 重试次数用尽仍是 429 的请求，记为失败，计入 **Error Request Count**，不计入 Retry Count。

---

## 6. 在 YAML 配置中使用

```yaml
endpoint:
  url: http://localhost:8000
  type: chat
  max_retries: 5
  retry_delay: 0.5
  retry_max_delay: 10
```

运行：`aiperf profile -f your-config.yaml`
