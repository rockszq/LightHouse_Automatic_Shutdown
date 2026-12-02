# LightHouse_Automatic_Shutdown

腾讯云轻量应用服务器流量监控脚本。定时检查多账号、多地域实例的套餐流量，达到阈值时自动关机；已关机且流量重新有余量时自动开机，并通过 TG 机器人发送通知。

## 工作原理

脚本先通过 `DescribeRegions` 获取当前账号支持的地域，再逐地域查询实例与流量套餐。

- 实例运行中且已用流量占比达到 `PERCENT`：调用 `StopInstances` 关机并发送通知。
- 实例已关机且已用流量占比低于 `PERCENT`：调用 `StartInstances` 开机并发送通知。
- 实例已关机且占比仍不低于 `PERCENT`：保持关机。
- 地域接口调用失败时回退到内置地域列表，避免监控完全中断。

默认阈值为 `0.95`，即已用流量达到套餐总量的 95%。

## 使用 GitHub Actions

1. Fork 本仓库到自己的 GitHub 账号。
2. 在 Fork 后的仓库中打开 `Settings` → `Secrets and variables` → `Actions`。
3. 添加以下 Repository secrets：

| Secret | 说明 |
| --- | --- |
| `SecretId` | 腾讯云 API 密钥 ID，多账号用英文逗号分隔 |
| `SecretKey` | 腾讯云 API 密钥 Key，顺序必须与 `SecretId` 一一对应 |
| `tgToken` | TG 机器人 token；留空则只记录日志、不发送通知 |

密钥获取地址：<https://console.cloud.tencent.com/cam/capi>

4. 可选配置：

| 名称 | 类型 | 说明 |
| --- | --- | --- |
| `tgBotUrl` | Secret | 自定义 TG 消息接口地址，默认使用内置接口 |
| `PERCENT` | Variable | 关机阈值，取值范围大于 0 且不超过 1，默认 `0.95` |

5. 在 `Actions` 页签手动运行 `LightHouse_Automatic_Shutdown`，检查日志确认配置正确。

默认调度为每小时第 15 分钟运行一次。修改 `.github/workflows/LH.yml` 中的 `cron` 即可调整频率。

## 本机运行

```bash
python -m pip install -r requirements.txt
export SecretId="your_secret_id"
export SecretKey="your_secret_key"
export tgToken="your_tg_token"
python LH.py
```

Windows PowerShell 可改用 `$env:SecretId = "your_secret_id"` 等方式设置环境变量。

配合 crontab 每小时第 15 分钟执行：

```text
15 * * * * /usr/bin/python3 /root/LightHouse_Automatic_Shutdown/LH.py >> /root/LightHouse_Automatic_Shutdown/LH.log 2>&1
```

## 配置说明

- 多账号：`SecretId` 与 `SecretKey` 均按相同顺序用英文逗号分隔，脚本会逐对处理。
- 通知：脚本通过 `tgBotUrl` 调用消息接口，消息内容会做 URL 编码；请求超时为 10 秒，失败只打印错误，不影响关机或开机操作。
- 地域：优先动态获取；`DescribeRegions` 失败时使用内置地域列表。
- 权限：腾讯云 API 密钥建议只授予轻量应用服务器实例查询、开机、关机相关权限。

## 依赖

- Python 3.12
- requests
- tencentcloud-sdk-python

## 许可证

MIT License，详见 `LICENSE`。
