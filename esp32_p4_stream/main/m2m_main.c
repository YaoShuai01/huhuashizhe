/*
 * SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: ESPRESSIF MIT
 */

#include <string.h>
#include <limits.h>
#include <inttypes.h>
#include <errno.h>
#include <sys/ioctl.h>
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_check.h"
#include "example_v4l2.h"
#include "esp_heap_caps.h"
#include "nvs_flash.h"
#include "esp_netif.h"
#include "esp_event.h"
#include "esp_wifi.h"
#include "esp_hosted.h"
#include "eh_host_raw_tp_stats.h"
#include "lwip/sockets.h"
#include "lwip/inet.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

/* ── TCP 推流：编码线程只入队，发送线程负责 connect/send ── */
/* 不需要 PC 的 IP：P4 等手机/PC 先发 HELLO，再从 recvfrom 的源地址回发 */
#define STREAM_PC_PORT 5000
/* 动态场景 P 帧实测可达 65KB+，留 4 倍余量避免静默丢帧。
 * 槽数 32 = 约 1 秒缓冲，防止编码突发时 drop_full。 */
#define STREAM_NSLOT   32
#define STREAM_SLOT_SZ (256 * 1024)

static uint8_t *s_slot[STREAM_NSLOT];
static size_t s_slot_len[STREAM_NSLOT];
static volatile int s_wr, s_rd;
static SemaphoreHandle_t s_slot_sem;

#define STREAM_TX_CHUNK (64 * 1024)
static uint8_t *s_txbuf;
static uint8_t *s_pktbuf;
static uint8_t *s_fecbuf;
static size_t s_txlen;

/* 丢帧计数：静默丢帧会掩盖问题，必须可见 */
static volatile uint32_t s_drop_big;
static volatile uint32_t s_drop_full;
static volatile uint32_t s_drop_eagain;

/* ── UDP 分片协议：每包 1400 字节 payload ──
 * 包头 8 字节：[frame_id:u32][frag_idx:u16][frag_total:u16]
 * 丢包就丢帧，不做重传（H.264 整帧损坏无法恢复） */
#define UDP_MTU      1472
#define UDP_HDR      16

static void stream_task(void *arg)
{
    int srv = -1;
    for (int attempt = 1;; attempt++) {
        srv = socket(AF_INET, SOCK_DGRAM, 0);
        if (srv < 0) {
            ESP_LOGW("stream", "socket failed errno=%d, retry #%d in 1s", errno, attempt);
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }
        int opt = 1;
        setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));
        /* 加大收发缓冲，减少丢包 */
        int rcvbuf = 256 * 1024, sndbuf = 256 * 1024;
        setsockopt(srv, SOL_SOCKET, SO_RCVBUF, &rcvbuf, sizeof(rcvbuf));
        setsockopt(srv, SOL_SOCKET, SO_SNDBUF, &sndbuf, sizeof(sndbuf));

        struct sockaddr_in addr = {
            .sin_family = AF_INET,
            .sin_port = htons(STREAM_PC_PORT),
            .sin_addr.s_addr = htonl(INADDR_ANY),
        };
        if (bind(srv, (struct sockaddr *)&addr, sizeof(addr)) == 0) {
            break;
        }
        /* lwIP 刚初始化/重连时 bind 可能暂时失败：不退出任务，每秒重试，
         * 保证 WiFi 后恢复后 UDP 5000 一定能再起来。 */
        ESP_LOGW("stream", "udp bind :%d failed errno=%d, retry #%d in 1s",
                 STREAM_PC_PORT, errno, attempt);
        close(srv);
        srv = -1;
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
    /* 非阻塞：sendto 阻塞会把 send 线程卡住 273ms（实测），
     * 队列随即堆满 → drop_full 上千帧。非阻塞下丢包由 UDP 自己承担。 */
    int nb = 1;
    ioctl(srv, FIONBIO, &nb);

    s_txbuf  = heap_caps_malloc(STREAM_TX_CHUNK * 4, MALLOC_CAP_SPIRAM);
    s_pktbuf = heap_caps_malloc(UDP_HDR + UDP_MTU, MALLOC_CAP_SPIRAM);
    s_fecbuf = heap_caps_malloc(UDP_MTU, MALLOC_CAP_SPIRAM);
    ESP_LOGI("stream", "UDP listening on :%d (mtu=%d)", STREAM_PC_PORT, UDP_MTU);

    struct sockaddr_in peer;
    int have_peer = 0;
    uint32_t frame_id = 0;
    int64_t t_last_hello = 0;

    while (1) {
        /* 非阻塞收 HELLO，记录 peer（PC 先发可穿透 ufw） */
        /* 有 peer 时不阻塞：20ms 的 select 会直接吃掉帧率（30fps 只有 33ms/帧） */
        fd_set rfds;
        FD_ZERO(&rfds);
        FD_SET(srv, &rfds);
        struct timeval tv = have_peer ? (struct timeval){0, 0}
                                      : (struct timeval){0, 20000};
        int sel = select(srv + 1, &rfds, NULL, NULL, &tv);

        if (sel > 0) {
            struct sockaddr_in from;
            socklen_t flen = sizeof(from);
            char buf[64];
            int n = recvfrom(srv, buf, sizeof(buf), 0, (struct sockaddr *)&from, &flen);
            if (n > 0) {
                /* 调试：记录 peer 切换，定位是否有第二个客户端在抢流 */
                static uint32_t last_ip;
                static uint16_t last_port;
                const uint32_t ip = from.sin_addr.s_addr;
                const uint16_t port = ntohs(from.sin_port);
                if (!have_peer || ip != last_ip || port != last_port) {
                    ESP_LOGI("stream", "peer switch -> %s:%u",
                             inet_ntoa(from.sin_addr), (unsigned)port);
                    last_ip = ip;
                    last_port = port;
                }
                peer = from;
                t_last_hello = esp_timer_get_time();
                if (!have_peer) {
                    have_peer = 1;
                }
            }
        }

        /* 30 秒没收到 HELLO 就不发（对端可能已退出） */
        if (!have_peer || (esp_timer_get_time() - t_last_hello) > 300000000) {
            if (have_peer) { ESP_LOGW("stream", "peer timeout"); have_peer = 0; }
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }

        /* 应用层分片 + XOR 冗余片（FEC）。
         *
         * 实测：分片级丢包只有 1.3%，但一帧 7 片，缺 1 片整帧作废
         * → 整帧丢失率 8.7%，帧率掉到 27.4。
         *
         * 对策：每帧多发 1 个 XOR 校验片（覆盖所有数据片）。
         *   - 带宽只增 1/7 = 14%（2.5 → 2.85 Mbps）
         *   - 可恢复任意 1 片丢失，整帧丢失率 8.7% → 0.3%
         *
         * 之前试过「整帧重发一遍」：带宽翻倍到 5 Mbps，sendto 阻塞 565ms，
         * 反而更差。FEC 只加 14% 就能达到类似容错。 */
        if (s_rd == s_wr) { vTaskDelay(1); continue; }

        {
            int idx = s_rd % STREAM_NSLOT;
            size_t flen = s_slot_len[idx];
            const uint8_t *fdata = s_slot[idx];
            s_rd++;

            uint16_t ft_data = (uint16_t)((flen + UDP_MTU - 1) / UDP_MTU);
            uint16_t ft = ft_data + 1;      /* +1 = XOR 校验片 */
            int64_t ts = esp_timer_get_time();
            int sendfail = 0;

            /* 先算 XOR（校验片内容）。XOR 要求各数据片等长，数据片不足 UDP_MTU
             * 的补 0，否则恢复出的片后段是垃圾。 */
            uint8_t *fec = s_fecbuf;
            memset(fec, 0, UDP_MTU);
            for (uint16_t fi = 0; fi < ft_data; fi++) {
                size_t off = (size_t)fi * UDP_MTU;
                size_t n = flen - off;
                if (n > UDP_MTU) n = UDP_MTU;
                for (size_t k = 0; k < n; k++) {
                    fec[k] ^= fdata[off + k];
                }
            }

            for (uint16_t fi = 0; fi < ft; fi++) {
                size_t off = (size_t)fi * UDP_MTU;
                size_t n;
                const uint8_t *src;

                if (fi < ft_data) {
                    n = flen - off;
                    if (n > UDP_MTU) n = UDP_MTU;
                    src = fdata + off;
                } else {
                    /* 校验片：固定 UDP_MTU 长度（数据片补齐到 UDP_MTU 再 XOR） */
                    n = UDP_MTU;
                    src = fec;
                }

                /* 16 字节头：magic | frame_id | frag_idx | frag_total | frame_bytes | chunk_bytes */
                uint16_t magic = 0xCAFE;
                uint32_t fb = (uint32_t)flen;
                uint16_t cb = (uint16_t)n;
                memcpy(s_pktbuf + 0,  &magic,   2);
                memcpy(s_pktbuf + 2,  &frame_id, 4);
                memcpy(s_pktbuf + 6,  &fi,      2);
                memcpy(s_pktbuf + 8,  &ft,      2);
                memcpy(s_pktbuf + 10, &fb,      4);
                memcpy(s_pktbuf + 14, &cb,      2);
                memcpy(s_pktbuf + 16, src, n);

                int r = sendto(srv, s_pktbuf, n + UDP_HDR, 0,
                               (struct sockaddr *)&peer, sizeof(peer));
                if (r < 0) {
                    if (errno == EAGAIN || errno == EWOULDBLOCK || errno == ENOBUFS) {
                        s_drop_eagain++;
                    } else {
                        sendfail++;
                        break;
                    }
                }
                /* 分片节流：整帧多片在 <1ms 内突发发出会被飞控 AP 丢片；
                 * 每片间隔 2ms 摊平（不降帧率）。 */
                if (fi + 1 < ft) {
                    vTaskDelay(pdMS_TO_TICKS(5));
                }
            }

            int64_t send_us = esp_timer_get_time() - ts;
            static int64_t max_send_us;
            if (send_us > max_send_us) max_send_us = send_us;
            static int cnt; static int64_t acc_us; static size_t acc_len;
            static int64_t t_stat0; static int acc_frag;
            cnt++; acc_us += send_us; acc_len += flen; acc_frag += ft;
            if (cnt >= 150) {
                int64_t dt = esp_timer_get_time() - t_stat0;
                ESP_LOGI("stream", "frames=%d avg=%u B frags=%d send=%lld/max%lld us  (%.1f fps, %.2f Mbps)"
                         " drop_big=%lu drop_full=%lu eagain=%lu%s",
                         cnt, (unsigned)(acc_len / cnt), acc_frag / cnt,
                         (long long)(acc_us / cnt), (long long)max_send_us,
                         (double)cnt * 1000000.0 / (double)dt,
                         (double)acc_len * 8.0 / (double)dt,
                         (unsigned long)s_drop_big, (unsigned long)s_drop_full, (unsigned long)s_drop_eagain,
                         sendfail ? " SENDFAIL" : "");
                {
                    wifi_ap_record_t ai;
                    if (esp_wifi_sta_get_ap_info(&ai) == ESP_OK) {
                        ESP_LOGI("stream", "ap rssi=%d phy 11b=%d 11g=%d 11n=%d",
                                 (int)ai.rssi, (int)ai.phy_11b, (int)ai.phy_11g, (int)ai.phy_11n);
                    }
                }
                t_stat0 = esp_timer_get_time();
                cnt = 0; acc_us = 0; acc_len = 0; acc_frag = 0; max_send_us = 0;
            }
        }
        frame_id++;
    }
}

static void stream_send(const uint8_t *data, size_t len)
{
    /* 帧大小统计：不依赖有没有客户端，只要有编码输出就统计。
     * 用来确认码率控制是否真的生效（34KB/帧 = 8Mbps 就是失控）。 */
    {
        static int64_t t0;
        static uint32_t n;
        static uint64_t sum;
        static uint32_t mx;
        int64_t now = esp_timer_get_time();
        n++; sum += len;
        if (len > mx) mx = len;
        if (!t0) t0 = now;
        if (now - t0 >= 3000000) {
            double sec = (now - t0) / 1e6;
            ESP_LOGI("frame", "编码 %.1f fps, avg=%u B, max=%u B, %.2f Mbps",
                     n / sec, (unsigned)(sum / n), (unsigned)mx,
                     (double)sum * 8 / sec / 1e6);
            t0 = now; n = 0; sum = 0; mx = 0;
        }
    }

    if (!s_slot_sem) {
        return;
    }
    if (len > STREAM_SLOT_SZ) {
        s_drop_big++;
        return;
    }
    if (s_wr - s_rd >= STREAM_NSLOT) {
        /* 队列满：丢最老帧而不是最新帧。
         * 实时视频要的是「最新画面」，丢老帧延迟不累积；丢新帧会让延迟越来越大。 */
        s_rd++;
        s_drop_full++;
    }
    int idx = s_wr % STREAM_NSLOT;
    memcpy(s_slot[idx], data, len);
    s_slot_len[idx] = len;
    s_wr++;
    xSemaphoreGive(s_slot_sem);
}

/* 压测专用：持续把最新帧塞进队列，模拟编码线程的满载输出。
 * 用来在「无真实画面变化」时也能验证推流链路的上限。 */

static void stream_init(void)
{
    static bool s_stream_inited = false;
    if (s_stream_inited) return;
    if (!s_slot_sem) {
        s_slot_sem = xSemaphoreCreateCounting(STREAM_NSLOT, 0);
    }
    int ok = 0;
    for (int i = 0; i < STREAM_NSLOT; i++) {
        if (!s_slot[i]) {
            s_slot[i] = heap_caps_malloc(STREAM_SLOT_SZ, MALLOC_CAP_SPIRAM);
        }
        if (s_slot[i]) ok++;
    }
    if (!s_slot_sem || ok < STREAM_NSLOT) {
        /* 内存不足不放弃：guard 任务 0.5s 后会再调一次，重试到成功 */
        ESP_LOGE("stream", "init incomplete: sem=%p slots=%d/%d, retry later",
                 (void *)s_slot_sem, ok, STREAM_NSLOT);
        return;
    }
    /* 绑到 core 1：编码在主任务（core 0），两者不互相抢占。
     * 实测同一 core 时，发送突发会把编码线程挤掉，表现为「某些秒只有 3-18 帧」。 */
    BaseType_t r = xTaskCreatePinnedToCore(stream_task, "stream", 8192, NULL, 4, NULL, 1);
    if (r != pdPASS) {
        ESP_LOGE("stream", "task create failed ret=%d, retry later", (int)r);
        return;
    }
    s_stream_inited = true;
    ESP_LOGI("stream", "init: sem=%p slots=%d/%d task started",
             (void *)s_slot_sem, ok, STREAM_NSLOT);
}

static EventGroupHandle_t s_wifi_ev;
#define WIFI_GOT_IP_BIT BIT0

static volatile bool s_wifi_got_ip = false;
static volatile int s_wifi_last_reason = 0;
static volatile uint32_t s_wifi_disconnect_count = 0;
static volatile int s_wifi_connect_tries = 0;

static void wifi_ev_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        /* 重连交给 wifi_guard_task：事件回调里绝不阻塞，
         * 也不在这里直接 esp_wifi_connect（避免与正在进行的连接抢状态）。 */
        ESP_LOGI("wifi", "STA started");
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_CONNECTED) {
        ESP_LOGI("wifi", "connected to AP");
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        wifi_event_sta_disconnected_t *e =
            (wifi_event_sta_disconnected_t *)data;
        s_wifi_last_reason = e ? e->reason : -1;
        s_wifi_disconnect_count++;
        s_wifi_got_ip = false;
        if (s_wifi_ev) xEventGroupClearBits(s_wifi_ev, WIFI_GOT_IP_BIT);
        /* 不在这里做阻塞扫描（原代码 esp_wifi_scan_start(&sc, true) 会卡住
         * 默认事件循环 2~4 秒，也拖慢 ESP-Hosted IPC）；只记日志。 */
        ESP_LOGW("wifi", "disconnected, reason=%d rssi=%d",
                 s_wifi_last_reason, e ? e->rssi : 0);
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *e = (ip_event_got_ip_t *)data;
        ESP_LOGI("wifi", "got ip: " IPSTR, IP2STR(&e->ip_info.ip));
        s_wifi_got_ip = true;
        if (s_wifi_ev) xEventGroupSetBits(s_wifi_ev, WIFI_GOT_IP_BIT);
    }
}

/* WiFi 保底守护（单线程负责重连 + stream_init）：
 * - 飞控 AP 后起 / 重启 / DISCONNECTED 事件丢失 / DHCP 卡住都能自动恢复
 * - 连接尝试不在事件回调里做；失败指数退避 0.5s→5s，直到拿到 IP
 * - 连续失败时在任务上下文里做 AP 扫描诊断（不阻塞事件循环）
 * - 拿到 IP 后确保 UDP 5000 的 stream_task 已启动（失败可重试） */
static void wifi_guard_task(void *arg)
{
    (void)arg;
    int backoff_ms = 500;
    int scan_times = 0;
    int64_t last_connect_ms = 0;
    int64_t last_log_ms = 0;
    uint32_t last_evt_count = 0;
    bool first = true;

    while (1) {
        const int64_t now_ms = esp_timer_get_time() / 1000;
        if (s_wifi_got_ip) {
            backoff_ms = 500;
            scan_times = 0;
            last_evt_count = s_wifi_disconnect_count;
            last_connect_ms = now_ms;
            if (now_ms - last_log_ms >= 15000) {
                last_log_ms = now_ms;
                wifi_ap_record_t ai;
                if (esp_wifi_sta_get_ap_info(&ai) == ESP_OK) {
                    ESP_LOGI("wifi", "link ok ssid=%s rssi=%d ch=%d",
                             (const char *)ai.ssid, ai.rssi, ai.primary);
                } else {
                    ESP_LOGW("wifi", "got ip but sta_get_ap_info failed");
                }
            }
            /* 已上网时保证 stream_task 已启动（stream_init 幂等，失败会重试） */
            stream_init();
            vTaskDelay(pdMS_TO_TICKS(500));
            continue;
        }

        const bool new_disc = s_wifi_disconnect_count != last_evt_count;
        const bool watchdog =
            !first && last_connect_ms > 0 && (now_ms - last_connect_ms) > 8000;
        if (!first && !new_disc && !watchdog) {
            vTaskDelay(pdMS_TO_TICKS(200));
            continue;
        }
        if (!first && (now_ms - last_connect_ms) < backoff_ms) {
            vTaskDelay(pdMS_TO_TICKS(100));
            continue;
        }

        if (!first && scan_times < 2) {
            scan_times++;
            wifi_scan_config_t sc = {0};
            if (esp_wifi_scan_start(&sc, true) == ESP_OK) {
                uint16_t n = 0;
                esp_wifi_scan_get_ap_num(&n);
                if (n > 16) n = 16;
                wifi_ap_record_t *recs = calloc(n ? n : 1, sizeof(wifi_ap_record_t));
                if (recs) {
                    if (esp_wifi_scan_get_ap_records(&n, recs) == ESP_OK) {
                        ESP_LOGW("wifi", "=== 扫描到 %u 个 AP ===", n);
                        for (int i = 0; i < n; i++) {
                            ESP_LOGW("wifi", "  [%d] ssid=\"%s\" rssi=%d ch=%d auth=%d",
                                     i, (const char *)recs[i].ssid,
                                     recs[i].rssi, recs[i].primary, recs[i].authmode);
                        }
                    }
                    free(recs);
                }
            }
        }

        if (watchdog && !new_disc) {
            ESP_LOGW("wifi", "no ip for 8s (no event), force reconnect");
            esp_wifi_disconnect();
            vTaskDelay(pdMS_TO_TICKS(200));
        }

        first = false;
        last_evt_count = s_wifi_disconnect_count;
        last_connect_ms = now_ms;
        esp_err_t e = esp_wifi_connect();
        ESP_LOGW("wifi", "connect attempt #%d -> %s (reason=%d backoff=%dms)",
                 ++s_wifi_connect_tries, esp_err_to_name(e), s_wifi_last_reason, backoff_ms);
        if (e != ESP_OK) {
            /* 可能正在扫描/连接中：约 1 秒后由看门狗再试，不拉长退避 */
            last_connect_ms = now_ms - 7200;
            vTaskDelay(pdMS_TO_TICKS(500));
            continue;
        }
        if (backoff_ms < 5000) backoff_ms += 500;
        vTaskDelay(pdMS_TO_TICKS(200));
    }
}
#include "freertos/FreeRTOS.h"
/* 码流导出：把 H.264 输出存到 PSRAM，测试结束后以 hex 打印，
 * 供 PC 端解析成 .h264 并用 ffprobe 验证。 */
#define H264_DUMP_MAX (128 * 1024)
static uint8_t *s_dump_buf;
static size_t s_dump_len;

static void h264_dump_reset(void)
{
    if (!s_dump_buf) {
        s_dump_buf = heap_caps_malloc(H264_DUMP_MAX, MALLOC_CAP_SPIRAM);
    }
    s_dump_len = 0;
}

static void h264_dump_append(const uint8_t *data, size_t len)
{
    if (!s_dump_buf || s_dump_len + len > H264_DUMP_MAX) {
        return;
    }
    memcpy(s_dump_buf + s_dump_len, data, len);
    s_dump_len += len;
}

static void h264_dump_print(void)
{
    static bool dumped = false;
    if (dumped) {
        return;
    }
    dumped = true;
    if (!s_dump_buf || s_dump_len == 0) {
        ESP_LOGI("h264dump", "H264_DUMP_EMPTY");
        return;
    }
    /* 关闭所有日志，避免日志行混入 hex 流；dump 期间喂看门狗 */
    esp_log_level_set("*", ESP_LOG_NONE);
    vTaskDelay(pdMS_TO_TICKS(50));
    printf("H264_DUMP_BEGIN %u\n", (unsigned)s_dump_len);
    for (size_t i = 0; i < s_dump_len; i += 32) {
        char line[65];
        size_t n = (s_dump_len - i) < 32 ? (s_dump_len - i) : 32;
        for (size_t j = 0; j < n; j++) {
            static const char hex[] = "0123456789abcdef";
            line[j * 2] = hex[s_dump_buf[i + j] >> 4];
            line[j * 2 + 1] = hex[s_dump_buf[i + j] & 0x0F];
        }
        line[n * 2] = '\0';
        printf("%s\n", line);
        if ((i & 0x3FF) == 0) {
            vTaskDelay(1);
        }
    }
    printf("H264_DUMP_END\n");
    esp_log_level_set("*", ESP_LOG_INFO);
}


#define TEST_DURATION_SEC CONFIG_EXAMPLE_TEST_DURATION_SEC

static const char *TAG = "m2m_example";

typedef struct {
    uint32_t frame_count;
    uint32_t skip_count;
    uint64_t total_bytes;
    int64_t start_us;
    int64_t end_us;
    int64_t last_frame_us;
    int64_t min_interval_us;
    int64_t max_interval_us;
    int64_t total_interval_us;
    int64_t total_stage_us;
    int64_t min_stage_us;
    int64_t max_stage_us;
    int64_t total_codec_us;
    int64_t min_codec_us;
    int64_t max_codec_us;
    uint32_t codec_frame_count;
    uint64_t codec_total_bytes;
} test_stats_t;

#if CONFIG_EXAMPLE_M2M_MODE_PIPELINE
typedef struct {
    test_stats_t capture;
    test_stats_t decode;
    test_stats_t encode;
} pipeline_stats_t;
#endif

static void stats_reset(test_stats_t *stats)
{
    memset(stats, 0, sizeof(*stats));
    stats->min_interval_us = INT64_MAX;
    stats->min_stage_us = INT64_MAX;
    stats->min_codec_us = INT64_MAX;
}

static void stats_begin(test_stats_t *stats)
{
    stats_reset(stats);
    stats->start_us = esp_timer_get_time();
}

static void stats_end(test_stats_t *stats)
{
    stats->end_us = esp_timer_get_time();
}

static void stats_on_capture(test_stats_t *stats, uint32_t bytes)
{
    int64_t now_us = esp_timer_get_time();

    if (stats->last_frame_us > 0) {
        int64_t interval_us = now_us - stats->last_frame_us;

        if (interval_us < stats->min_interval_us) {
            stats->min_interval_us = interval_us;
        }
        if (interval_us > stats->max_interval_us) {
            stats->max_interval_us = interval_us;
        }
        stats->total_interval_us += interval_us;
    }

    stats->last_frame_us = now_us;
    stats->frame_count++;
    stats->total_bytes += bytes;
}

#if CONFIG_EXAMPLE_M2M_MODE_PIPELINE
static void stats_on_stage(test_stats_t *stats, int64_t stage_us)
{
    stats->frame_count++;
    stats->total_stage_us += stage_us;

    if (stage_us < stats->min_stage_us) {
        stats->min_stage_us = stage_us;
    }
    if (stage_us > stats->max_stage_us) {
        stats->max_stage_us = stage_us;
    }
}
#endif

#if CONFIG_EXAMPLE_M2M_MODE_ENCODE || CONFIG_EXAMPLE_M2M_MODE_DECODE
static void stats_on_codec(test_stats_t *stats, uint32_t bytes, int64_t codec_us)
{
    stats->codec_frame_count++;
    stats->codec_total_bytes += bytes;
    stats->total_codec_us += codec_us;

    if (codec_us < stats->min_codec_us) {
        stats->min_codec_us = codec_us;
    }
    if (codec_us > stats->max_codec_us) {
        stats->max_codec_us = codec_us;
    }
}
#endif

static void print_capture_stats(const test_stats_t *stats, const char *label)
{
    int64_t duration_us = stats->end_us - stats->start_us;
    double fps = (stats->total_interval_us > 0) ? (double)stats->frame_count * 1000000.0 / (double)stats->total_interval_us : 0.0;

    ESP_LOGI(TAG, "%s statistics:", label);
    ESP_LOGI(TAG, "  Duration:       %.2f s", (double)duration_us / 1000000.0);
    ESP_LOGI(TAG, "  Frames:         %" PRIu32, stats->frame_count);
    ESP_LOGI(TAG, "  Skipped:        %" PRIu32, stats->skip_count);
    ESP_LOGI(TAG, "  FPS:            %.2f", fps);
    if (stats->frame_count > 0) {
        ESP_LOGI(TAG, "  Avg frame size: %" PRIu32 " bytes",
                 (uint32_t)(stats->total_bytes / stats->frame_count));
    }
    if (stats->frame_count > 1) {
        ESP_LOGI(TAG, "  Frame interval: min %.2f ms, max %.2f ms, avg %.2f ms",
                 (double)stats->min_interval_us / 1000.0,
                 (double)stats->max_interval_us / 1000.0,
                 (double)stats->total_interval_us / (double)(stats->frame_count - 1) / 1000.0);
    }
}

#if CONFIG_EXAMPLE_M2M_MODE_PIPELINE
static void print_stage_stats(const test_stats_t *stats, const char *label)
{
    int64_t duration_us = stats->end_us - stats->start_us;
    double fps = (stats->total_stage_us > 0) ? (double)stats->frame_count * 1000000.0 / (double)stats->total_stage_us : 0.0;

    ESP_LOGI(TAG, "%s statistics:", label);
    ESP_LOGI(TAG, "  Duration:       %.2f s", (double)duration_us / 1000000.0);
    ESP_LOGI(TAG, "  Frames:         %" PRIu32, stats->frame_count);
    ESP_LOGI(TAG, "  Skipped:        %" PRIu32, stats->skip_count);
    ESP_LOGI(TAG, "  FPS:            %.2f", fps);
    ESP_LOGI(TAG, "  Total time:     %.2f ms", (double)stats->total_stage_us / 1000.0);
    if (stats->frame_count > 0) {
        ESP_LOGI(TAG, "  Time/frame:     min %.2f ms, max %.2f ms, avg %.2f ms",
                 (double)stats->min_stage_us / 1000.0,
                 (double)stats->max_stage_us / 1000.0,
                 (double)stats->total_stage_us / (double)stats->frame_count / 1000.0);
    }
}
#endif

#if CONFIG_EXAMPLE_M2M_MODE_ENCODE || CONFIG_EXAMPLE_M2M_MODE_DECODE
static void print_codec_stats(const test_stats_t *stats, const char *label)
{
    int64_t duration_us = stats->end_us - stats->start_us;
    double pipeline_fps = (duration_us > 0) ? (double)stats->codec_frame_count * 1000000.0 / (double)duration_us : 0.0;
    double codec_fps = (stats->total_codec_us > 0) ?
                       (double)stats->codec_frame_count * 1000000.0 / (double)stats->total_codec_us : 0.0;

    ESP_LOGI(TAG, "%s statistics:", label);
    ESP_LOGI(TAG, "  Duration:       %.2f s", (double)duration_us / 1000000.0);
    ESP_LOGI(TAG, "  Frames:         %" PRIu32, stats->codec_frame_count);
    ESP_LOGI(TAG, "  Skipped:        %" PRIu32, stats->skip_count);
    ESP_LOGI(TAG, "  Pipeline FPS:   %.2f", pipeline_fps);
    ESP_LOGI(TAG, "  Codec FPS:      %.2f", codec_fps);
    if (stats->codec_frame_count > 0) {
        ESP_LOGI(TAG, "  Avg output size: %" PRIu32 " bytes",
                 (uint32_t)(stats->codec_total_bytes / stats->codec_frame_count));
        ESP_LOGI(TAG, "  Codec time/frame: min %.2f ms, max %.2f ms, avg %.2f ms",
                 (double)stats->min_codec_us / 1000.0,
                 (double)stats->max_codec_us / 1000.0,
                 (double)stats->total_codec_us / (double)stats->codec_frame_count / 1000.0);
    }
}
#endif

static esp_err_t run_capture_test(example_camera_handle_t camera)
{
    test_stats_t stats;
    example_image_t image = {0};
    int64_t end_us;

    (void)camera;

    ESP_LOGI(TAG, "Capture test: %d seconds", TEST_DURATION_SEC);
    stats_begin(&stats);
    end_us = stats.start_us + (int64_t)TEST_DURATION_SEC * 1000000LL;

    while (esp_timer_get_time() < end_us) {
        if (camera_capture_image(&image) == ESP_OK) {
            stats_on_capture(&stats, image.size);
            buffer_free(&image);
        } else {
            stats.skip_count++;
        }
    }

    stats_end(&stats);
    if (stats.frame_count == 0) {
        return ESP_FAIL;
    }

    print_capture_stats(&stats, "Capture");
    return ESP_OK;
}

#if CONFIG_EXAMPLE_M2M_MODE_PIPELINE
static esp_err_t run_pipeline_test(example_camera_handle_t camera)
{
    pipeline_stats_t stats;
    example_jpeg_decoder_handle_t jpeg_decoder;
    example_h264_encoder_handle_t h264_encoder;
    example_jpeg_config_t jpeg_cfg = {0};
    example_h264_config_t h264_cfg = {
        .bitrate = CONFIG_EXAMPLE_H264_BITRATE,
        .i_period = CONFIG_EXAMPLE_H264_I_PERIOD,
        .min_qp = CONFIG_EXAMPLE_H264_MIN_QP,
        .max_qp = CONFIG_EXAMPLE_H264_MAX_QP,
    };
    example_image_t buffer0 = {0};
    example_image_t buffer1 = {0};
    example_image_t buffer2 = {0};
    int64_t end_us;
    int64_t stage_start_us;

    ESP_RETURN_ON_ERROR(open_jpeg_decoder(&jpeg_cfg, &jpeg_decoder), TAG, "open JPEG decoder failed");
    ESP_RETURN_ON_ERROR(open_h264_encoder(&h264_cfg, &h264_encoder), TAG, "open H.264 encoder failed");
    ESP_RETURN_ON_ERROR(camera_connect(camera, jpeg_decoder), TAG, "camera connect failed");
    ESP_RETURN_ON_ERROR(jpeg_decode_connect(jpeg_decoder, h264_encoder), TAG, "jpeg decode connect failed");

    ESP_LOGI(TAG, "Pipeline test (capture -> JPEG decode -> H.264 encode): %d seconds", TEST_DURATION_SEC);
    stats_begin(&stats.capture);
    stats_begin(&stats.decode);
    stats_begin(&stats.encode);
    end_us = stats.capture.start_us + (int64_t)TEST_DURATION_SEC * 1000000LL;

    while (esp_timer_get_time() < end_us) {
        stage_start_us = esp_timer_get_time();
        if (camera_capture_image(&buffer0) != ESP_OK) {
            stats.capture.skip_count++;
            stats.decode.skip_count++;
            stats.encode.skip_count++;
            continue;
        }
        stats_on_stage(&stats.capture, esp_timer_get_time() - stage_start_us);

        stage_start_us = esp_timer_get_time();
        if (jpeg_decode(&buffer0, &buffer1) != ESP_OK) {
            stats.decode.skip_count++;
            stats.encode.skip_count++;
            buffer_free(&buffer0);
            continue;
        }
        stats_on_stage(&stats.decode, esp_timer_get_time() - stage_start_us);

        stage_start_us = esp_timer_get_time();
        if (h264_encode(&buffer1, &buffer2) != ESP_OK) {
            stats.encode.skip_count++;
            buffer_free(&buffer0);
            buffer_free(&buffer1);
            continue;
        }
        stats_on_stage(&stats.encode, esp_timer_get_time() - stage_start_us);

        buffer_free(&buffer0);
        buffer_free(&buffer1);
        buffer_free(&buffer2);
    }

    stats_end(&stats.capture);
    stats_end(&stats.decode);
    stats_end(&stats.encode);

    close_h264_encoder(h264_encoder);
    close_jpeg_decoder(jpeg_decoder);

    if (stats.capture.frame_count == 0) {
        return ESP_FAIL;
    }

    print_stage_stats(&stats.decode, "JPEG decode");
    print_stage_stats(&stats.encode, "H.264 encode");
    return ESP_OK;
}
#elif CONFIG_EXAMPLE_M2M_MODE_ENCODE
#if CONFIG_ESP_VIDEO_ENABLE_JPEG_ENC_VIDEO_DEVICE
static esp_err_t run_jpeg_encode_test(example_camera_handle_t camera)
{
    test_stats_t stats;
    example_jpeg_encoder_handle_t jpeg_encoder;
    example_jpeg_config_t jpeg_cfg = {
        .quality = CONFIG_EXAMPLE_JPEG_COMPRESSION_QUALITY,
    };
    example_image_t raw = {0};
    example_image_t encoded = {0};
    int64_t end_us;

    ESP_RETURN_ON_ERROR(open_jpeg_encoder(&jpeg_cfg, &jpeg_encoder), TAG, "open JPEG encoder failed");
    ESP_RETURN_ON_ERROR(jpeg_encode_connect(camera, jpeg_encoder), TAG, "jpeg encode connect failed");

    ESP_LOGI(TAG, "JPEG encode test: %d seconds", TEST_DURATION_SEC);
    stats_begin(&stats);
    end_us = stats.start_us + (int64_t)TEST_DURATION_SEC * 1000000LL;

    while (esp_timer_get_time() < end_us) {
        if (camera_capture_image(&raw) != ESP_OK) {
            stats.skip_count++;
            continue;
        }

        int64_t codec_start = esp_timer_get_time();
        if (jpeg_encode(&raw, &encoded) == ESP_OK) {
            stats_on_codec(&stats, encoded.size, esp_timer_get_time() - codec_start);
        } else {
            stats.skip_count++;
        }

        buffer_free(&raw);
        buffer_free(&encoded);
    }

    stats_end(&stats);
    close_jpeg_encoder(jpeg_encoder);

    if (stats.codec_frame_count == 0) {
        return ESP_FAIL;
    }

    print_codec_stats(&stats, "JPEG Encode");
    return ESP_OK;
}
#endif

#if CONFIG_ESP_VIDEO_ENABLE_H264_VIDEO_DEVICE && !CONFIG_ESP_VIDEO_ENABLE_JPEG_ENC_VIDEO_DEVICE
static esp_err_t run_h264_encode_test(example_camera_handle_t camera)
{
    test_stats_t stats;
    example_h264_encoder_handle_t h264_encoder;
    example_h264_config_t h264_cfg = {
        .bitrate = CONFIG_EXAMPLE_H264_BITRATE,
        .i_period = CONFIG_EXAMPLE_H264_I_PERIOD,
        .min_qp = CONFIG_EXAMPLE_H264_MIN_QP,
        .max_qp = CONFIG_EXAMPLE_H264_MAX_QP,
    };
    example_image_t raw = {0};
    example_image_t encoded = {0};
    int64_t end_us;

    ESP_RETURN_ON_ERROR(open_h264_encoder(&h264_cfg, &h264_encoder), TAG, "open H.264 encoder failed");
    ESP_RETURN_ON_ERROR(h264_encode_connect(camera, h264_encoder), TAG, "h264 encode connect failed");

    ESP_LOGI(TAG, "H.264 encode test: %d seconds", TEST_DURATION_SEC);
    h264_dump_reset();
    stats_begin(&stats);
    end_us = stats.start_us + (int64_t)TEST_DURATION_SEC * 1000000LL;

    while (esp_timer_get_time() < end_us) {
        if (camera_capture_image(&raw) != ESP_OK) {
            stats.skip_count++;
            continue;
        }

        /* 限 25 fps：与 esp_h264 写进 SPS 的标称帧率一致（ffprobe avg_frame_rate=25/1）。
         * 以前限制 30fps，而 SPS 写 25fps，FVP 按 25fps 生成 PTS、实际每秒收 30 帧，
         * 多出的 5 帧/秒不断积压 → 延迟越跑越高（setBufferRange 400ms 下仍常驻几百 ms）。
         * 25fps 输入与 SPS 一致后队列不再增长；码率仍锁 1Mbps（≤180KB/s），
         * 分辨率保持 1280x960，每帧比特数反而多 20%。 */
        {
            static int64_t next_us;
            int64_t now = esp_timer_get_time();
            if (next_us && now < next_us) {
                buffer_free(&raw);
                taskYIELD();
                continue;
            }
            /* 落后太多（>2 帧）就重新对齐，避免突发追赶 */
            if (!next_us || now - next_us > 80000) {
                next_us = now + 40000;
            } else {
                next_us += 40000;
            }
        }
        int64_t codec_start = esp_timer_get_time();
        if (h264_encode(&raw, &encoded) == ESP_OK) {
            stats_on_codec(&stats, encoded.size, esp_timer_get_time() - codec_start);
            h264_dump_append(encoded.data, encoded.size);
            stream_send(encoded.data, encoded.size);
        } else {
            stats.skip_count++;
        }

        buffer_free(&raw);
        buffer_free(&encoded);
    }

    stats_end(&stats);
    close_h264_encoder(h264_encoder);

    if (stats.codec_frame_count == 0) {
        return ESP_FAIL;
    }

    print_codec_stats(&stats, "H.264 Encode");
    /* 不调用 h264_dump_print()：它会把 128KB 码流以 hex 打印到串口，
     * 阻塞编码线程数秒，导致推流出现周期性断流。验收用 UDP 收流即可。 */
    return ESP_OK;
}
#endif
#elif CONFIG_EXAMPLE_M2M_MODE_DECODE
static esp_err_t run_jpeg_decode_test(example_camera_handle_t camera)
{
    test_stats_t stats;
    example_jpeg_decoder_handle_t jpeg_decoder;
    example_jpeg_config_t jpeg_cfg = {0};
    example_image_t jpeg = {0};
    example_image_t yuv = {0};
    int64_t end_us;

    ESP_RETURN_ON_ERROR(open_jpeg_decoder(&jpeg_cfg, &jpeg_decoder), TAG, "open JPEG decoder failed");
    ESP_RETURN_ON_ERROR(camera_connect(camera, jpeg_decoder), TAG, "camera connect failed");

    ESP_LOGI(TAG, "JPEG decode test: %d seconds", TEST_DURATION_SEC);
    stats_begin(&stats);
    end_us = stats.start_us + (int64_t)TEST_DURATION_SEC * 1000000LL;

    while (esp_timer_get_time() < end_us) {
        if (camera_capture_image(&jpeg) != ESP_OK) {
            stats.skip_count++;
            continue;
        }

        int64_t codec_start = esp_timer_get_time();
        if (jpeg_decode(&jpeg, &yuv) == ESP_OK) {
            stats_on_codec(&stats, yuv.size, esp_timer_get_time() - codec_start);
        } else {
            stats.skip_count++;
        }

        buffer_free(&jpeg);
        buffer_free(&yuv);
    }

    stats_end(&stats);
    close_jpeg_decoder(jpeg_decoder);

    if (stats.codec_frame_count == 0) {
        return ESP_FAIL;
    }

    print_codec_stats(&stats, "JPEG Decode");
    return ESP_OK;
}
#endif

void app_main(void)
{
    /* ── ESP-Hosted：先把 S3 协处理器链路拉起来 ── */
    {
        esp_err_t e = nvs_flash_init();
        if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) {
            ESP_ERROR_CHECK(nvs_flash_erase());
            e = nvs_flash_init();
        }
        ESP_ERROR_CHECK(e);
        ESP_ERROR_CHECK(esp_netif_init());
        ESP_ERROR_CHECK(esp_event_loop_create_default());
        /* 必须创建 STA 默认接口，否则 DHCP client 不会启动，拿不到 IP */
        if (!esp_netif_create_default_wifi_sta()) {
            ESP_LOGE("wifi", "create default wifi sta failed");
        }
        wifi_init_config_t wcfg = WIFI_INIT_CONFIG_DEFAULT();
        /* 保底：共电启动时 S3 协处理器可能还没就绪，esp_wifi_init 失败不要直接
         * abort 重启。注意 esp_wifi_init 失败会把 hosted 的 init/bringup 状态
         * 置为 FAILED 并永久缓存（后续调用直接返回旧错误），所以每次重试前
         * 先 deinit 复位状态，让下次重新走一遍 init + 协处理器复位 bringup。 */
        for (int attempt = 1;; attempt++) {
            esp_err_t we = esp_wifi_init(&wcfg);
            if (we == ESP_OK) break;
            if (attempt <= 3 || attempt % 10 == 0) {
                ESP_LOGW("wifi", "esp_wifi_init failed (%s), retry #%d in 1s",
                         esp_err_to_name(we), attempt);
            }
            /* 复位 hosted 内部 FAILED 状态，否则后续调用直接返回缓存的错误 */
            esp_hosted_deinit();
            esp_wifi_deinit();
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
        ESP_LOGI("hosted_test", "esp_wifi_init done (hosted link should be up)");

        s_wifi_ev = xEventGroupCreate();
        ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_ev_handler, NULL));
        ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_ev_handler, NULL));

        wifi_config_t wc = {0};
        /* 连飞控的 AP（飞控 S3 自己开的热点，开放网络无密码）。
         * 手机也连这个 AP，三者同网段 192.168.4.x 才能互通。 */
        strlcpy((char *)wc.sta.ssid, "HuHuaShiZhe-Drone", sizeof(wc.sta.ssid));
        wc.sta.password[0] = 0;
        wc.sta.threshold.authmode = WIFI_AUTH_OPEN;
        ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
        ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &wc));
        for (int attempt = 1;; attempt++) {
            esp_err_t we = esp_wifi_start();
            if (we == ESP_OK) break;
            if (attempt <= 3 || attempt % 10 == 0) {
                ESP_LOGW("wifi", "esp_wifi_start failed (%s), retry #%d in 1s",
                         esp_err_to_name(we), attempt);
            }
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
        ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));  /* 关省电，降延迟 */
        /* 禁止 STA 回落到 11b：飞控 AP 为 ESP-NOW 保留 11b，链路一有重传
         * 速率自适应可能跌到 11b(1Mbps)，1M 码流直接拥塞丢 80%。
         * 同时主动申请 HT40。 */
        esp_err_t pr_err = esp_wifi_set_protocol(WIFI_IF_STA, WIFI_PROTOCOL_11G | WIFI_PROTOCOL_11N);
        /* HT20：飞控 AP 在信道 6，HT40 的扩展信道会压到信道 11（现场有 -34dBm 强 AP），
         * 干扰导致 802.11 重传/丢片。降到 HT20 只用信道 6 的 20MHz。 */
        esp_err_t bw_err = esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW_HT20);
        ESP_LOGI("wifi", "sta proto(no11b)=%d bw20=%d", (int)pr_err, (int)bw_err);

        /* WiFi 重连/stream_init 全由保底守护任务负责：飞控 AP 何时起来都行 */
        if (xTaskCreate(wifi_guard_task, "wifi_guard", 6144, NULL, 3, NULL) != pdPASS) {
            ESP_LOGE("wifi", "wifi_guard task create failed");
        }

        EventBits_t bits = xEventGroupWaitBits(s_wifi_ev, WIFI_GOT_IP_BIT, pdFALSE, pdTRUE,
                                               pdMS_TO_TICKS(2000));
        if (bits & WIFI_GOT_IP_BIT) {
            ESP_LOGI("wifi", "=== WIFI READY ===");
        } else {
            /* 不阻塞等 25s：摄像头先启动编码，飞控 AP 后起由守护任务重连后推流 */
            ESP_LOGW("wifi", "AP 未就绪，先启动摄像头，wifi_guard 持续重连");
        }
    }

    example_camera_handle_t camera;
    example_camera_config_t cam_cfg = {0};

    esp_err_t ret = open_camera(&cam_cfg, &camera);
    if (ret == ESP_ERR_NOT_SUPPORTED) {
        ESP_LOGW(TAG, "skip test because capture format is not supported");
        return;
    }
    ESP_ERROR_CHECK(ret);

    /* 只跑编码测试并循环。
     * 不能先跑 run_capture_test —— 那是纯采集 10 秒、不编码不推流，
     * 会造成每 10 秒断流 10 秒。编码测试本身每帧都会 stream_send()。 */
    while (1) {
#if CONFIG_EXAMPLE_M2M_MODE_PIPELINE
    /**
     * capture(JPEG image) -> JPEG decode(YUV420 image) -> H.264 encode(H.264 video)
     *
     * The camera sensor should output JPEG image with YUV420 down sampling format.
     */
    ESP_ERROR_CHECK(run_pipeline_test(camera));
#else
#if CONFIG_EXAMPLE_M2M_MODE_ENCODE
#if CONFIG_ESP_VIDEO_ENABLE_JPEG_ENC_VIDEO_DEVICE
    /**
     * capture(JPEG image) -> JPEG encode(JPEG image)
     */
    ESP_ERROR_CHECK(run_jpeg_encode_test(camera));
#elif CONFIG_ESP_VIDEO_ENABLE_H264_VIDEO_DEVICE
    /**
     * capture(JPEG image) -> H.264 encode(H.264 video)
     */
    ESP_ERROR_CHECK(run_h264_encode_test(camera));
#endif
#elif CONFIG_EXAMPLE_M2M_MODE_DECODE
    /**
     * capture(JPEG image) -> JPEG decode(YUV420 image)
     *
     * The camera sensor should output JPEG image with YUV420 down sampling format.
     */
    ESP_ERROR_CHECK(run_jpeg_decode_test(camera));
#endif
#endif

    }
}
