# ESP32-P4 图传推流固件（esp32_p4_stream）

ESP32-P4 + OV5647 采集 → H.264 硬件编码 → ESP32-S3 协处理器（ESP-Hosted）→ WiFi → UDP 5000 直推手机 App 的快速遥控页。

## 协议

- 16 字节头（小端）：`magic(2)=0xCAFE | frame_id(4) | frag_idx(2) | frag_total(2) | frame_bytes(4) | chunk_bytes(2)`
- 分片 1472 字节，最后一片是 XOR 校验片（可恢复任意 1 片丢失）
- App 先发 1 字节 `HELLO`（`H`）到 192.168.4.x:5000，P4 从 `recvfrom` 源地址记录 peer 后开始推流；30 秒无 HELLO 停发
- 参数：800x640 RAW8、H.264 QP 固定 51、GOP=1、码率目标 1.45Mbps

## 构建

需要 ESP-IDF v5.5.x（含 P4 支持）：

```bash
idf.py set-target esp32p4
idf.py build
idf.py -p /dev/ttyACM0 flash monitor
```

依赖由 ESP Component Registry 自动拉取：`esp_video 2.6.x`、`espressif/esp_hosted 3.1.0`、`espressif/esp_wifi_remote 1.6+`；
`components/example_video_common` 随工程自带（版本与 esp_video 2.6.x 配套，注册表无发布）。

## 串口（115200）

- 日志里出现 `wifi: link ok ssid=HuHuaShiZhe-Drone` 表示 P4 已连上飞控 AP
- 手机侧统计：`入 xxx KB/s · 包 xxx/s · 帧 xxx`

## 共电启动兜底（与飞控同电上电）

电池供电时 S3 协处理器可能晚于 P4 就绪。本工程做了两层兜底：

1. `CONFIG_ESP_HOSTED_HOST_CP_BRINGUP_ON_TIMEOUT_REATTEMPT=y`（`sdkconfig.defaults`）：
   ESP-Hosted bringup 超时后脉冲复位协处理器并重试（默认 `NONE` 只返回 `-EIO`，且会把失败状态缓存成
   `INIT_FAILED` / `BRINGUP_FAILED`，后续调用直接返回旧错误）。
2. `main/m2m_main.c` 的 `esp_wifi_init` 重试循环：每次失败后调 `esp_hosted_deinit()` / `esp_wifi_deinit()`
   复位内部状态，否则“每秒重试”从第二次起是空转。

串口可看到 `bring-up timed out; re-attempt x/3`，随后 `got ip: 192.168.4.x`。
若 3 次重试后仍失败，属于供电硬件问题（S3 始终起不来），需改供电/电容。
