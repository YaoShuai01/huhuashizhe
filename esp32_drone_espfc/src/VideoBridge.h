#pragma once

// P4 → 飞控图传桥：USB-Serial-JTAG 收 H.264 NAL，按 1400 字节分段 UDP 单播给手机 APP
void videoBridgeBegin();

// 注册"非视频字节行处理器"：USB 口同时是视频通道和控制台，
// VideoBridge 收到以 \n 结尾的 ASCII 行（如 PC 发的 LIST/DUMP 命令）时回调
typedef void (*VbLineHandler)(const char* line);
void videoBridgeSetLineHandler(VbLineHandler cb);

// 日志导出（DUMP/TAIL）期间屏蔽 VB 周期统计与行回显，防止混入导出数据
void videoBridgeSetStatsMute(bool mute);

// 日志导出期间临时提高本任务优先级（默认被 pidTask 饿到 ~600B/s）
void videoBridgeSetDumpBoost(bool boost);

// espfc.begin() 启动 WiFi AP 后由 main.cpp 置位。
// 图传任务必须等它为真才能建 socket：lwIP 未初始化时 socket 调用会断言重启。
extern volatile bool g_wifiReady;

// 画质档位（手机 → 飞控 → P4）：10=质量 20=均衡 30=快速
// P4 每 500ms 通过 CDC 发 "?VQ" 询问，本函数设置的值会在下一次询问时回给 P4
void videoSetFps(int fps);
