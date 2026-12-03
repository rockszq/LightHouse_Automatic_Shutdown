# LightHouse_Automatic_Shutdown

多云实例流量守卫。按 provider 查询实例流量，达到阈值时自动关机；已关机且流量有余量时自动开机，并通过 TG 机器人发送通知。同时提供甲骨文免费实例保活脚本。

## 新手一键安装

SSH 登录服务器后，直接执行：

```bash
curl -fsSL https://raw.githubusercontent.com/rockszq/LightHouse_Automatic_Shutdown/main/install.sh | bash
```

脚本会安装 git、Python 3、pip 和 cron，把项目克隆到 `~/.lighthouse_guard`，创建 Python 虚拟环境，并生成 `~/.lighthouse_guard/config.env`。接下来只需要：

```bash
nano ~/.lighthouse_guard/config.env
~/.lighthouse_guard/run.sh
```

腾讯云轻量用户只需在 `config.env` 填 `SecretId` 和 `SecretKey`；AWS 用户把 `PROVIDER` 改为 `aws` 并填写 `AWS_*`；任意 Linux 服务器把 `PROVIDER` 改为 `ssh` 并填写 `SSH_*`；甲骨文用户填写 `ORACLE_SSH_TARGETS` 后运行 `~/.lighthouse_guard/keepalive.sh`。

确认手动运行正常后，开启定时任务：

```bash
~/.lighthouse_guard/install.sh --with-cron --with-keepalive-cron
```

如果不想直接管道执行脚本，可以先下载查看再运行：

```bash
curl -fsSLO https://raw.githubusercontent.com/rockszq/LightHouse_Automatic_Shutdown/main/install.sh
bash install.sh
```

## 甲骨文实例本机一键保活（SSH 登录后执行）

登录甲骨文免费实例后，直接执行这一条：

```bash
curl -fsSL https://raw.githubusercontent.com/rockszq/LightHouse_Automatic_Shutdown/main/install_oracle_keepalive.sh | sudo bash
```

这条命令只做保活：不需要云 API Key、不需要配置 SSH 目标、不需要装 pip 依赖。脚本把项目装到 `$HOME/.oracle_keepalive`（用 `sudo` 时是 `/root/.oracle_keepalive`），生成 `config.env`，并启用每天 03:17 的定时任务； systemd 可用时用 `Persistent=true` 的 timer，错过的时间点在开机后补跑，否则回退到 cron。运行时进程为最低调度优先级（`nice 19`），内存占用只补足到设定水位且保留至少 `max(10% 总内存, 512MB)` 可用量。

后续管理：

```bash
~/.oracle_keepalive/keepalive-local.sh --status                 # 查看生效配置
journalctl -u lh-oracle-keepalive.timer --no-pager              # systemd 定时状态
tail -f ~/.oracle_keepalive/keepalive.log                       # cron 模式日志
~/.oracle_keepalive/install_oracle_keepalive.sh uninstall       # 卸载定时，保留配置
```

要调整参数，编辑 `~/.oracle_keepalive/config.env` 中的 `ORACLE_CPU_SECONDS`、`ORACLE_CPU_TARGET`、`ORACLE_MEMORY_RATIO`、`ORACLE_NETWORK_INTERVAL`；内存比例设为 `0` 可关闭内存负载。CPU 默认对每个逻辑核心做 30% 占空比，既越过 20% 闲置判据，也不会像满载脚本那样抢资源；网络默认每小时一次轻量心跳。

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

OCI 官方 Always Free 文档写明：若 7 天内 **CPU 第 95 百分位低于 20%**、**网络利用率低于 20%**、**内存利用率低于 20%（仅 A1 机型）** 三项同时成立，实例可能被判为空闲并回收。三项是 AND 关系，顶住任意一项即可；95 分位意味着不必全天高负载，每天一段约 2 小时的脉冲通常足够。来源：<https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm>（Idle Compute Instances）。这是回收实例的政策，与「账户长期闲置被暂停」是两件事。

`oracle_keepalive.py` 产生有界的 CPU、内存和网络活动，并用 `/tmp/lh_oracle_keepalive.lock` 防止重复启动。OCI API 无法在 guest 内制造利用率，所以采用带内方式，支持两种入口：

- 本机模式：`oracle_keepalive.py --local`，即上面的一键命令，实例自己运行负载。
- 远程模式：控制端通过 SSH 把负载下发到 `ORACLE_SSH_TARGETS`，需要 `paramiko`。

负载进程以 `nice 19` 运行，真实业务优先；内存按 `/proc/meminfo` 的 `MemAvailable` 只补差额，可用量低于水位线时立即释放；每轮结束自动退出，不常驻占资源。

| 名称 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `ORACLE_LOCAL` | Variable | `1` | `1` 在本机跑负载；`0` 时使用 SSH 远程模式 |
| `ORACLE_KEEPALIVE_ENABLED` | Variable | `false` | 设为 `true` 时启用定时 workflow |
| `ORACLE_SSH_TARGETS` | Secret | 远程模式必填 | 甲骨文实例 SSH 目标，格式同上；本机模式留空 |
| `ORACLE_CPU_SECONDS` | Variable | `7200` | 单轮负载持续秒数 |
| `ORACLE_CPU_THREADS` | Variable | `0` | CPU worker 数，`0` 表示按逻辑核心数自动 |
| `ORACLE_CPU_TARGET` | Variable | `0.30` | 每核占空比，需高于官方 20% 闲置线 |
| `ORACLE_MEMORY_RATIO` | Variable | `0.25` | 目标总内存利用率，只补差额，设为 `0` 关闭 |
| `ORACLE_NETWORK_INTERVAL` | Variable | `3600` | 网络心跳间隔秒数 |
| `ORACLE_NETWORK_URLS` | Variable | Oracle 与 Google 首页 | 网络心跳目标，英文逗号分隔，留空关闭 |

一键安装的本机定时默认每天 03:17（实例本地时区）触发，负载运行约 2 小时；GitHub Actions 的定时 workflow 默认每天 UTC 00:17 触发。阈值和持续时间应按实例规格调整，可用 `keepalive-local.sh --status` 查看生效值。

## GitHub Actions

仓库包含两个 workflow：

- `LH.yml`：每小时第 15 分钟执行流量检查。
- `oracle-keepalive.yml`：每天执行保活，需先把 `ORACLE_KEEPALIVE_ENABLED` 设为 `true`。

在 `Settings` → `Secrets and variables` → `Actions` 中按上表填写 Secrets 和 Variables，然后手动运行一次确认日志。未配置所选 provider 的凭证时，流量检查会打印明确警告并跳过，不会造成仓库初始状态下每小时一次的无意义失败；配置完成后自动生效。

## 本机运行

按一键安装后，推荐直接运行包装脚本：

```bash
nano ~/.lighthouse_guard/config.env
~/.lighthouse_guard/run.sh
~/.lighthouse_guard/keepalive.sh
```

如果只想在甲骨文实例本机保活，用一键命令安装后运行：

```bash
~/.oracle_keepalive/keepalive-local.sh --status
~/.oracle_keepalive/keepalive-local.sh
```

包装脚本会自动加载 `config.env`，并优先使用虚拟环境中的 Python。也可以手动运行：

```bash
python -m pip install -r requirements.txt
export PROVIDER=tencent
export SecretId="your_secret_id"
export SecretKey="your_secret_key"
python LH.py

export ORACLE_SSH_TARGETS="ubuntu@your-oracle-host"
python oracle_keepalive.py

# 在本机直接跑保活负载（无需 paramiko）
python oracle_keepalive.py --local
```

定时任务是：`~/.lighthouse_guard/install.sh --with-cron --with-keepalive-cron`。如需手写 crontab，命令如下：

```text
15 * * * * /root/.lighthouse_guard/run.sh >> /root/.lighthouse_guard/traffic.log 2>&1
17 0 * * * /root/.lighthouse_guard/keepalive.sh >> /root/.lighthouse_guard/keepalive.log 2>&1
```

## 依赖

- Python 3.12
- requests、tencentcloud-sdk-python、boto3、paramiko

## 许可证

MIT License，详见 `LICENSE`。
