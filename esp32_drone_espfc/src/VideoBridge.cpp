// P4 → 飞控 SPI 图传桥（UDP 单播版）
// 接线：双 C 口 USB 直连，P4 OTG 口（主机）→ 飞控 USB-C（USB-Serial-JTAG 设备）。
// 差分信号抗电机干扰远优于杜邦线 SPI；数据协议与原 SPI 完全一致
// 输入：P4 发 'H''V' + type(2) + len32 + H.264 Annex-B
// 输出：手机 APP 每秒发一次订阅包 "HVS1" 到 8889，飞控把视频按 1400 字节分段单播回手机
//
// 为什么不用 TCP：ESP32 lwIP 的 TCP 发送窗口只有 5744 字节，手机省电模式下 RTT 约 50ms，
// 实测吞吐被锁在 0.4~0.9Mbps，扛不住 3Mbps 视频（每 5 秒丢 4000+ 段，画面只剩彩色竖线）。
// UDP 没有窗口限制，手机端重组后本地喂给解码器。

#include "VideoBridge.h"

#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <string.h>
#include "driver/usb_serial_jtag.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"

#define VB_UDP_PORT  8889
#define VB_SEG_MAX   1400
// GOP=1 时每帧都是 IDR（1280x960 约 12-40KB = 9-29 段）。
// 现在是 P4 直连 AP 推 UDP 5000，不再经 STM32/S3 的 USB 桥，这个队列
// 只在旧 USB 图传链路用得上；64 段约 90KB 内部 RAM，会把飞控 AP 的
// lwIP/WiFi 转发内存挤到 4-18KB（实测 150 包/s 只转发 44 包/s）。
// 降到 8 段（约 11KB），省 ~80KB 给 AP 转发。
#define VB_TXQ_LEN   8
#define VB_PEER_TTL  3000   // 手机 3 秒没发订阅就停发视频

// 18 字节分片头：'H''V' 0x03 | seq(4) | idx(2) | cnt(2) | nal_len(4) | seg_len(2) | 0
#define VB_UDP_HDR   18

// 由 main.cpp 在 espfc.begin()（内部启动 WiFi AP）之后置位。
// 图传任务必须等 WiFi 就绪后才能建 socket：lwIP 未初始化时 socket 调用会断言重启。
volatile bool g_wifiReady = false;

typedef struct {
    uint32_t seq;        // 第几个 NAL
    uint32_t nal_len;    // 本 NAL 总字节
    uint16_t idx;        // 第几段
    uint16_t cnt;        // 总段数
    uint16_t len;        // 本段字节
    uint8_t  data[VB_SEG_MAX];
} VbSeg;

static QueueHandle_t s_txq = nullptr;
static IPAddress s_peer;
static volatile uint32_t s_peerMs = 0;

/* ── VQ 画质档位（手机 → 飞控 → P4）──
 * 手机在 8888 遥控包里带 VQ:10/20/30；
 * P4 是 USB 主机，每 500ms 通过 CDC 日志通道发 "?VQ" 主动询问，
 * 这里回 "VQ:<fps>"。 */
static volatile int s_vq_fps = 30;   /* 默认快速档，与 P4 固件默认一致 */

void videoSetFps(int fps)
{
    if (fps == 10 || fps == 20 || fps == 30) {
        s_vq_fps = fps;
        printf("[VB] VQ set %d fps\n", fps);
        fflush(stdout);
    }
}

/* 控制帧（HV type=0x03）：P4 发的 "?VQ" 走独立帧类型，
 * 不和视频字节流混在一起，避免逐字节扫描整帧视频数据。 */
static void handle_ctrl_frame(const uint8_t *payload, uint32_t len)
{
    if (len >= 3 && payload[0] == '?' && payload[1] == 'V' && payload[2] == 'Q') {
        char out[16];
        const int n = snprintf(out, sizeof(out), "VQ:%d\n", s_vq_fps);
        usb_serial_jtag_write_bytes(out, n, pdMS_TO_TICKS(20));
    }
}

static uint8_t  s_hdr[8];
static int      s_hdr_n = 0;
static uint32_t s_nal_len = 0;
static uint32_t s_nal_pos = 0;
static uint16_t s_seg_idx = 0;
static uint16_t s_seg_cnt = 0;
static uint8_t  s_seg[VB_SEG_MAX];
static int      s_seg_n = 0;
static uint32_t s_frame_seq = 0;
static volatile uint32_t s_drop_segs = 0;

// 非视频行处理器（由 main.cpp 注册，处理 LIST/DUMP 等控制台命令）
static VbLineHandler s_line_cb = nullptr;

// 日志导出期间屏蔽 VB 的周期统计/行回显打印，避免混进导出数据流
static volatile bool s_mute_stats = false;

void videoBridgeSetStatsMute(bool mute)
{
  s_mute_stats = mute;
}

// 日志导出提速：导出跑在本任务里（优先级 2），会被 pidTask(10) 饿到只有
// ~600B/s。导出期间把本任务临时提到 12（图传空闲时不占 CPU），完事恢复
static TaskHandle_t s_dumpBoostTask = nullptr;

void videoBridgeSetDumpBoost(bool boost)
{
  if (boost) {
    if (!s_dumpBoostTask) {
      s_dumpBoostTask = xTaskGetCurrentTaskHandle();
      vTaskPrioritySet(s_dumpBoostTask, 12);
    }
  } else {
    if (s_dumpBoostTask) {
      vTaskPrioritySet(s_dumpBoostTask, 2);
      s_dumpBoostTask = nullptr;
    }
  }
}

void videoBridgeSetLineHandler(VbLineHandler cb)
{
    s_line_cb = cb;
}

// H.264 NAL 类型统计（5=IDR, 7=SPS, 8=PPS, 1=非IDR slice）
static uint32_t s_cnt_sps = 0;
static uint32_t s_cnt_pps = 0;
static uint32_t s_cnt_idr = 0;
static uint32_t s_cnt_slice = 0;

// 缓存 SPS/PPS：手机中途订阅时先补发，否则解码器不知道分辨率，永远等不到首帧
static uint8_t s_sps[128];
static uint8_t s_pps[128];
static volatile int s_sps_n = 0;
static volatile int s_pps_n = 0;

// 扫描一段 Annex-B 数据：缓存 SPS/PPS，统计 IDR/slice。
// P4 每帧输出的是"起始码 + NAL"的整帧数据，必须按起始码解析，不能看首字节。
static void scan_annexb(const uint8_t* p, int n)
{
    int i = 0;
    while (i + 3 <= n) {
        int scLen = 0;
        if (p[i] == 0 && p[i + 1] == 0 && p[i + 2] == 1) {
            scLen = 3;
        } else if (i + 4 <= n && p[i] == 0 && p[i + 1] == 0 && p[i + 2] == 0 && p[i + 3] == 1) {
            scLen = 4;
        }
        if (!scLen) {
            i++;
            continue;
        }
        const int h = i + scLen;
        if (h >= n) {
            break;
        }
        const uint8_t t = p[h] & 0x1F;

        // 找下一个起始码，确定本 NAL 长度
        int e = h + 1;
        while (e + 3 <= n) {
            if (p[e] == 0 && p[e + 1] == 0 && p[e + 2] == 1) break;
            if (e + 4 <= n && p[e] == 0 && p[e + 1] == 0 && p[e + 2] == 0 && p[e + 3] == 1) break;
            e++;
        }
        const int len = e - h;

        if (t == 7 && len > 0 && len + 4 <= (int)sizeof(s_sps)) {
            if (s_sps_n == 0) {
                printf("[VB] got sps %d bytes\n", len);
                fflush(stdout);
            }
            // 带起始码缓存：补发时必须是一个完整合法的 Annex-B NAL
            s_sps[0] = 0; s_sps[1] = 0; s_sps[2] = 0; s_sps[3] = 1;
            memcpy(s_sps + 4, p + h, len);
            s_sps_n = len + 4;
            s_cnt_sps++;
        } else if (t == 8 && len > 0 && len + 4 <= (int)sizeof(s_pps)) {
            if (s_pps_n == 0) {
                printf("[VB] got pps %d bytes\n", len);
                fflush(stdout);
            }
            s_pps[0] = 0; s_pps[1] = 0; s_pps[2] = 0; s_pps[3] = 1;
            memcpy(s_pps + 4, p + h, len);
            s_pps_n = len + 4;
            s_cnt_pps++;
        } else if (t == 5) {
            s_cnt_idr++;
        } else if (t == 1) {
            s_cnt_slice++;
        }
        i = h + 1;
    }
}

static void send_seg()
{
    if (s_seg_n <= 0 || !s_txq) {
        return;
    }
    scan_annexb(s_seg, s_seg_n);
    static VbSeg txseg;
    txseg.seq = s_frame_seq;
    txseg.nal_len = s_nal_len;
    txseg.idx = s_seg_idx;
    txseg.cnt = s_seg_cnt;
    txseg.len = (uint16_t)s_seg_n;
    memcpy(txseg.data, s_seg, s_seg_n);
    if (xQueueSend(s_txq, &txseg, 0) != pdTRUE) {
        // 队列满：丢掉最旧的一段再塞新数据。
        // 每秒一次的 IDR 是大突发（几十 KB），队列不够深会被截断，
        // 整个关键帧作废 → 手机端要等到下一个 IDR 才能恢复，看起来就是"反复花屏"。
        static VbSeg old;
        xQueueReceive(s_txq, &old, 0);
        s_drop_segs++;   // 避免拖死 SPI
        if (xQueueSend(s_txq, &txseg, 0) != pdTRUE) {
            s_drop_segs++;
        }
    }
}

// 直接把一小段 NAL 发出去（用于订阅时补发 SPS/PPS）
static void send_direct(WiFiUDP& udp, const IPAddress& ip, const uint8_t* data, int len, uint32_t seq)
{
    uint8_t uh[VB_UDP_HDR] = {
        'H', 'V', 0x03,
        (uint8_t)(seq), (uint8_t)(seq >> 8), (uint8_t)(seq >> 16), (uint8_t)(seq >> 24),
        0, 0,                          // idx
        1, 0,                          // cnt
        (uint8_t)(len), (uint8_t)(len >> 8), (uint8_t)(len >> 16), (uint8_t)(len >> 24),
        (uint8_t)(len), (uint8_t)(len >> 8),
        0
    };
    udp.beginPacket(ip, VB_UDP_PORT);
    udp.write(uh, sizeof(uh));
    udp.write(data, len);
    udp.endPacket();
}

// UDP 发送任务：收手机订阅包、单播视频
static void videoTxTask(void* arg)
{
    (void)arg;
    while (!g_wifiReady) {
        vTaskDelay(pdMS_TO_TICKS(50));
    }
    vTaskDelay(pdMS_TO_TICKS(500));   // AP 配置生效后会重启一次，等它稳定

    WiFiUDP udp;
    if (!udp.begin(VB_UDP_PORT)) {
        printf("[VB] udp bind %d failed, video disabled\n", VB_UDP_PORT);
        fflush(stdout);
        vTaskDelete(nullptr);
        return;
    }
    printf("[VB] udp ready port=%d heap=%u\n", VB_UDP_PORT, (unsigned)ESP.getFreeHeap());
    fflush(stdout);

    bool peerValid = false;
    bool paramSent = false;
    uint32_t statT = millis();
    uint32_t statBytes = 0;
    uint32_t statPkts = 0;
    static VbSeg seg;

    while (true) {
        const int n = udp.parsePacket();
        if (n > 0) {
            uint8_t buf[16];
            const int len = udp.read(buf, sizeof(buf));
            if (len >= 4 && buf[0] == 'H' && buf[1] == 'V' && buf[2] == 'S' && buf[3] == '1') {
                const IPAddress ip = udp.remoteIP();
                if (!peerValid || ip != s_peer) {
                    printf("[VB] udp peer %s\n", ip.toString().c_str());
                    fflush(stdout);
                    paramSent = false;
                }
                s_peer = ip;
                s_peerMs = millis();
                peerValid = true;
            }
        }

        // 手机中途接入拿不到 SPS/PPS，解码器无法初始化：参数集一到就补发一次
        if (peerValid && !paramSent && s_sps_n > 0 && s_pps_n > 0) {
            send_direct(udp, s_peer, s_sps, s_sps_n, 0xFFFFFFF0u);
            send_direct(udp, s_peer, s_pps, s_pps_n, 0xFFFFFFF1u);
            paramSent = true;
            printf("[VB] send sps=%d pps=%d to %s\n",
                   s_sps_n, s_pps_n, s_peer.toString().c_str());
            fflush(stdout);
        }

        if (xQueueReceive(s_txq, &seg, pdMS_TO_TICKS(10)) == pdTRUE) {
            if (peerValid && millis() - s_peerMs <= VB_PEER_TTL) {
                uint8_t uh[VB_UDP_HDR] = {
                    'H', 'V', 0x03,
                    (uint8_t)(seg.seq), (uint8_t)(seg.seq >> 8),
                    (uint8_t)(seg.seq >> 16), (uint8_t)(seg.seq >> 24),
                    (uint8_t)(seg.idx), (uint8_t)(seg.idx >> 8),
                    (uint8_t)(seg.cnt), (uint8_t)(seg.cnt >> 8),
                    (uint8_t)(seg.nal_len), (uint8_t)(seg.nal_len >> 8),
                    (uint8_t)(seg.nal_len >> 16), (uint8_t)(seg.nal_len >> 24),
                    (uint8_t)(seg.len), (uint8_t)(seg.len >> 8),
                    0
                };
                udp.beginPacket(s_peer, VB_UDP_PORT);
                udp.write(uh, sizeof(uh));
                udp.write(seg.data, seg.len);
                udp.endPacket();
                statBytes += seg.len;
                statPkts++;
            } else if (peerValid) {
                peerValid = false;
                printf("[VB] udp peer timeout, video paused\n");
                fflush(stdout);
            }
        }

        // 每 5 秒打印 UDP 出口速率和丢段数
        const uint32_t nowMs = millis();
        if (nowMs - statT >= 5000) {
            printf("[VB] udp %u B/s %u pkt/s drop=%u heap=%u\n",
                   (unsigned)(statBytes * 1000 / (nowMs - statT)),
                   (unsigned)(statPkts * 1000 / (nowMs - statT)),
                   (unsigned)s_drop_segs,
                   (unsigned)ESP.getFreeHeap());
            fflush(stdout);
            statT = nowMs;
            statBytes = 0;
            statPkts = 0;
        }
    }
}

static void feed_byte(uint8_t b)
{
    if (s_hdr_n < 8) {
        if (s_hdr_n == 0) {
            if (b == 'H') {
                s_hdr[0] = b;
                s_hdr_n = 1;
            }
            return;
        }
        if (s_hdr_n == 1) {
            if (b == 'V') {
                s_hdr[1] = b;
                s_hdr_n = 2;
            } else if (b != 'H') {
                s_hdr_n = 0;
            }
            return;
        }
        s_hdr[s_hdr_n++] = b;
        if (s_hdr_n == 8) {
            /* 0x02 = H.264 视频帧；0x03 = 控制命令（?VQ） */
            if (s_hdr[2] != 0x02 && s_hdr[2] != 0x03) {
                s_hdr_n = 0;
                return;
            }
            s_nal_len = (uint32_t)s_hdr[3] | ((uint32_t)s_hdr[4] << 8) |
                        ((uint32_t)s_hdr[5] << 16) | ((uint32_t)s_hdr[6] << 24);
            if (s_nal_len == 0 || s_nal_len > 500000) {
                s_hdr_n = 0;
                return;
            }
            s_nal_pos = 0;
            s_seg_idx = 0;
            s_seg_cnt = (uint16_t)((s_nal_len + VB_SEG_MAX - 1) / VB_SEG_MAX);
            s_seg_n = 0;
        }
        return;
    }

    if (s_hdr[2] == 0x03) {
        /* 控制帧：不需要分段转发，攒完就地处理 */
        if (s_seg_n < VB_SEG_MAX) {
            s_seg[s_seg_n++] = b;
        }
        s_nal_pos++;
        if (s_nal_pos == s_nal_len) {
            handle_ctrl_frame(s_seg, (uint32_t)s_seg_n);
            s_seg_n = 0;
            s_hdr_n = 0;
        }
        return;
    }

    s_seg[s_seg_n++] = b;
    s_nal_pos++;
    if (s_seg_n == VB_SEG_MAX || s_nal_pos == s_nal_len) {
        send_seg();
        s_seg_n = 0;
        s_seg_idx++;
        if (s_nal_pos == s_nal_len) {
            s_frame_seq++;
            s_hdr_n = 0;
        }
    }
}

static void videoBridgeTask(void* arg)
{
    (void)arg;

    // USB-Serial-JTAG 是 P4→飞控的图传数据入口（双 C 口直连）。
    // Arduino 核心可能已经装过该驱动（HWCDC），重复安装返回 INVALID_STATE 属正常
    usb_serial_jtag_driver_config_t usb_cfg = {
        .tx_buffer_size = 2048,
        .rx_buffer_size = 8192,
    };
    if (usb_serial_jtag_driver_install(&usb_cfg) != ESP_OK) {
        printf("[VB] usb-serial-jtag driver already installed, continue\n");
        fflush(stdout);
    }

    uint8_t tmp[256];
    char line[48];
    int line_n = 0;

    uint32_t statT = millis();
    uint32_t statBytes = 0;

    while (true) {
        const int n = usb_serial_jtag_read_bytes(tmp, sizeof(tmp), pdMS_TO_TICKS(20));
        for (int i = 0; i < n; i++) {
            feed_byte(tmp[i]);

            // 同一口兼顾控制台：收集可打印 ASCII 行，\n 结束时交给行处理器。
            // 视频二进制流里凑出 "DUMP\n" 这种序列的概率可忽略；
            // 不可打印字节会不断重置行缓冲，天然防误触发
            const char c = (char)tmp[i];
            if (s_line_cb) {
                if (c == '\n') {
                    line[line_n] = '\0';
                    if (line_n > 0) {
                        if (!s_mute_stats) {
                            printf("[VB] line rx: %s\n", line);
                            fflush(stdout);
                        }
                        s_line_cb(line);
                    }
                    line_n = 0;
                } else if (c >= 0x20 && c < 0x7F && line_n < (int)sizeof(line) - 1) {
                    line[line_n++] = c;
                } else if (c != '\r') {
                    line_n = 0;
                }
            }
        }
        statBytes += (uint32_t)n;

        // 每 5 秒打印 USB 吞吐：0 表示 P4 没在推流（未上电/C 口没接好）
        const uint32_t nowMs = millis();
        if (nowMs - statT >= 5000) {
            if (!s_mute_stats) {
                printf("[VB] usb %u B/s sps=%u pps=%u idr=%u p=%u heap=%u\n",
                       (unsigned)(statBytes * 1000 / (nowMs - statT)),
                       (unsigned)s_cnt_sps, (unsigned)s_cnt_pps,
                       (unsigned)s_cnt_idr, (unsigned)s_cnt_slice,
                       (unsigned)ESP.getFreeHeap());
                fflush(stdout);
            }
            statT = nowMs;
            statBytes = 0;
        }
    }
}

void videoBridgeBegin()
{
    if (!s_txq) {
        s_txq = xQueueCreate(VB_TXQ_LEN, sizeof(VbSeg));
    }
    if (!s_txq) {
        printf("[VB] tx queue alloc failed, video disabled\n");
        fflush(stdout);
        return;
    }
    printf("[VB] tx queue %u seg, heap=%u\n", (unsigned)VB_TXQ_LEN, (unsigned)ESP.getFreeHeap());
    fflush(stdout);
    xTaskCreatePinnedToCore(videoTxTask, "video_tx", 5120, nullptr, 1, nullptr, 0);
    // USB 接收任务优先级高于图传发送任务；pidTask(10) 与遥控 UDP(3) 永远更高
    xTaskCreatePinnedToCore(videoBridgeTask, "video_bridge", 5120, nullptr, 2, nullptr, 0);
}
