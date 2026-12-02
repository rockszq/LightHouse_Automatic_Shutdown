# LightHouse_Automatic_Shutdown

多云实例流量守卫。按 provider 查询实例流量，达到阈值时自动关机；已关机且流量有余量时自动开机，并通过 TG 机器人发送通知。同时提供甲骨文免费实例保活脚本。

## 支持的 provider

| `PROVIDER` | 说明 | 必要依赖 |
| --- | --- | --- |
| `tencent` | 默认值，腾讯云轻量应用服务器 | tencentcloud-sdk-python |
| `aws` | AWS EC2，按 CloudWatch 出向流量统计 | boto3 |
| `ssh` | 任意 SSH 可达服务器，由用户自定义用量、关机、开机命令 | paramiko |

`LH.py` 只依赖 provider 返回的统一实例模型，新增云厂商时只需实现 `providers/base.py` 中的接口。

## 通用配置

| 环境变量 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `PROVIDER` | Variable | `tencent` | 选择 provider |
| `PERCENT` | Variable | `0.95` | 关机阈值，大于 0 且不超过 1 |
| `AUTO_START` | Variable | `1` | 设为 `0` 时只关不启 |
| `tgToken` | Secret | 空 | TG 机器人 token，留空则只写日志 |
| `tgBotUrl` | Secret | 内置地址 | 自定义 TG 消息接口 |

通知请求带 10 秒超时，消息内容会做 URL 编码，通知失败不影响开关机动作。

## 腾讯云轻量配置

沿用原有 Secrets，无需改动：

| Secret | 说明 |
| --- | --- |
| `SecretId` | API 密钥 ID，多账号用英文逗号分隔 |
| `SecretKey` | API 密钥 Key，顺序必须与 ID 对应 |

地域优先通过 `DescribeRegions` 动态发现，失败时回退到内置列表。密钥获取地址：<https://console.cloud.tencent.com/cam/capi>

## AWS 配置

| 名称 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `AWS_ACCESS_KEY_ID` | Secret | 空 | 使用 runner 的 IAM Role 时可留空 |
| `AWS_SECRET_ACCESS_KEY` | Secret | 空 | 同上 |
| `AWS_SESSION_TOKEN` | Secret | 空 | 临时凭证时填写 |
| `AWS_REGIONS` | Variable | `AWS_DEFAULT_REGION` 或 `us-east-1` | 多个地域用英文逗号分隔 |
| `AWS_INSTANCE_IDS` | Variable | 空 | 留空表示处理地域内全部 running 和 stopped 实例，建议显式指定 |
| `AWS_TRAFFIC_LIMIT_GB` | Variable | `100` | 每月出向流量配额，单位 GB |
| `AWS_INCLUDE_INBOUND` | Variable | `0` | 设为 `1` 时把 NetworkIn 也计入用量 |

脚本从当月 1 日零点起累加 CloudWatch `NetworkOut` 的 `Sum`，按 `PERCENT` 判断是否停机。AWS 没有腾讯云式的套餐流量字段，因此该配额需要自行设定。

## 通用 SSH 配置

任意能 SSH 登录的 Linux 服务器都可使用。目标机上的 `SSH_USAGE_CMD` 输出一行 JSON：

```json
{"used_bytes": 53687091200, "total_bytes": 107374182400, "state": "RUNNING"}
```

| 名称 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `SSH_TARGETS` | Secret | 必填 | `user@host:port` 列表，英文逗号分隔，端口可省略 |
| `SSH_PRIVATE_KEY` | Secret | 空 | GitHub Actions 自动写入 `~/.ssh/id_ed25519` |
| `SSH_PASSWORD` | Secret | 空 | 不用私钥时填写 |
| `SSH_STRICT_HOST_KEY` | Variable | `1` | 设为 `0` 时自动接受新主机密钥，仅限可信网络 |
| `SSH_USAGE_CMD` | Variable | 返回零用量 | 查询用量命令 |
| `SSH_STOP_CMD` | Secret | 空 | 关机命令，为空则跳过 |
| `SSH_START_CMD` | Secret | 空 | 开机命令，为空则跳过 |
| `SSH_TIMEOUT` | Variable | `10` | SSH 超时秒数 |

## 甲骨文免费实例保活

`oracle_keepalive.py` 通过 SSH 在实例内部启动一个后台进程，产生有界的 CPU、内存和网络活动，并用 `/tmp/lh_oracle_keepalive.lock` 防止重复启动。OCI API 无法在 guest 内制造利用率，所以采用带内方式。

| 名称 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `ORACLE_KEEPALIVE_ENABLED` | Variable | `false` | 设为 `true` 时启用定时 workflow |
| `ORACLE_SSH_TARGETS` | Secret | 必填 | 甲骨文实例 SSH 目标，格式同上 |
| `ORACLE_CPU_SECONDS` | Variable | `7200` | 单轮负载持续秒数 |
| `ORACLE_CPU_THREADS` | Variable | `2` | CPU 忙循环线程数 |
| `ORACLE_MEMORY_RATIO` | Variable | `0.25` | 占用物理内存比例，设为 `0` 关闭 |
| `ORACLE_NETWORK_URLS` | Variable | Oracle 与 Google 首页 | 网络心跳目标，英文逗号分隔 |

默认每天 UTC 00:17 触发一次，负载在远端后台运行约 2 小时。阈值和持续时间应按实例规格和当前平台策略调整；官方 FAQ 明确 Always Free 资源不会因试用结束被回收，同时也提示账户长期闲置可能被暂停，社区则普遍用 CPU、内存、网络活动降低回收风险。

## GitHub Actions

仓库包含两个 workflow：

- `LH.yml`：每小时第 15 分钟执行流量检查。
- `oracle-keepalive.yml`：每天执行保活，需先把 `ORACLE_KEEPALIVE_ENABLED` 设为 `true`。

在 `Settings` → `Secrets and variables` → `Actions` 中按上表填写 Secrets 和 Variables，然后手动运行一次确认日志。

## 本机运行

```bash
python -m pip install -r requirements.txt
export PROVIDER=tencent
export SecretId="your_secret_id"
export SecretKey="your_secret_key"
python LH.py

export ORACLE_SSH_TARGETS="ubuntu@your-oracle-host"
python oracle_keepalive.py
```

保活脚本本机运行时使用 `ORACLE_SSH_TARGETS` 与本地 SSH 配置，不依赖 GitHub Secrets。

配合 crontab 每小时执行流量检查：

```text
15 * * * * /usr/bin/python3 /root/LightHouse_Automatic_Shutdown/LH.py >> /root/LightHouse_Automatic_Shutdown/LH.log 2>&1
```

## 依赖

- Python 3.12
- requests、tencentcloud-sdk-python、boto3、paramiko

## 许可证

MIT License，详见 `LICENSE`。
