/**
 * ESP32-P4 + OV5647 H.264 实时推流
 *
 * OV5647 MIPI-CSI → ISP(RGB565) → 硬件 H.264 → 原生 USB-Serial-JTAG → 电脑
 * 协议：'H''V' + type(0x02) + len32(LE) + H.264 Annex-B 数据
 */
#include <stdio.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <sys/ioctl.h>
#include <sys/mman.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "nvs_flash.h"
#include "driver/usb_serial_jtag.h"
#include "usb/usb_host.h"
#include "driver/ppa.h"
#include "esp_cache.h"
#include "linux/videodev2.h"

#include "example_video_common.h"
#include "esp_h264_enc_single_hw.h"
#include "esp_h264_alloc.h"

static const char *TAG = "P4H264";

#define CAPTURE_BUFFERS 2

/* ── 画质档位（手机 app 通过 飞控 → P4 下发）──
 * 三档只改 fps，码率恒锁 1.8 Mbps VBR（VBR 会自动把省下的比特补给每一帧）。
 *   质量 Q=10fps · 均衡 B=20fps · 快速 F=30fps
 * 30fps 是默认档（live_view.py 的视觉逻辑）。 */
#define VQ_QUALITY  10
#define VQ_BALANCE  20
#define VQ_FAST     30
static volatile int s_target_fps = VQ_FAST;   /* 由 VQ 命令运行时修改 */
// 飞控→手机下行实测上限 ~2.2Mbps（~195包/秒）。
// 锁定 1.8Mbps VBR：留 0.4Mbps 余量给 IDR 突发和 WiFi 重传。
#define TARGET_BITRATE  (1800 * 1000)
#define SEND_CHUNK      4096

/* 输出分辨率：1280x960 采集 → PPA 硬件缩放 → 800x600 编码。
 *
 * 为什么必须缩放：飞控 AP 下行实测上限约 2.2 Mbps。
 *   1280x960 @1.5Mbps@30fps = 0.04 bit/像素 → 动态画面全是块效应
 *   800x600  @1.5Mbps@30fps = 0.21 bit/像素 → 5 倍改善，基本看不到块
 * 800/1280 = 600/960 = 0.625 = 10/16，PPA 缩放精度正好整除，不裁切、不丢视场。 */
#define OUT_WIDTH       800
#define OUT_HEIGHT      600
#define SRC_WIDTH       1280
#define SRC_HEIGHT      960
// PPA 缩放精度 1/16；800/1280 = 10/16 = 0.625，整除不丢视场
#define PPA_SCALE       (10.0f / 16.0f)
#define PPA_CROP_W      ((uint32_t)(OUT_WIDTH / PPA_SCALE) & ~1u)   /* 1280 */
#define PPA_CROP_H      ((uint32_t)(OUT_HEIGHT / PPA_SCALE) & ~1u)  /* 960 */
#define PPA_OFF_X       (((SRC_WIDTH - PPA_CROP_W) / 2) & ~1u)
#define PPA_OFF_Y       (((SRC_HEIGHT - PPA_CROP_H) / 2) & ~1u)

/* P4 → 飞控：双 C 口 USB 直连（P4 OTG 口作主机，飞控 USB-Serial-JTAG 作 CDC 设备）。
 * 差分信号抗电机干扰远优于杜邦线 SPI；飞控固件的收发逻辑保持不变 */
#define CDC_CHUNK       1024

static void fourcc_str(uint32_t f, char out[5]) {
    out[0] = (char)(f & 0xff);
    out[1] = (char)((f >> 8) & 0xff);
    out[2] = (char)((f >> 16) & 0xff);
    out[3] = (char)((f >> 24) & 0xff);
    out[4] = '\0';
}

/* 诊断：把编码输入的一帧抽样成 100x75，用十六进制走日志通道输出，PC 端还原成图片，
 * 用来确认 ISP/PPA 出来的画面本身有没有问题（默认关闭） */
#define DUMP_FRAME_ENABLE 0
#if DUMP_FRAME_ENABLE
#define DUMP_STEP 8
static void dump_frame(const uint8_t *buf, int w, int h)
{
    const int ow = w / DUMP_STEP;
    const int oh = h / DUMP_STEP;
    ESP_LOGW(TAG, "@@HEX %d %d@@", ow, oh);
    for (int y = 0; y < oh; y++) {
        const uint16_t *src = (const uint16_t *)buf + (size_t)(y * DUMP_STEP) * w;
        char line[81];
        int n = 0;
        for (int x = 0; x < ow; x++) {
            n += snprintf(line + n, sizeof(line) - n, "%04x", src[x * DUMP_STEP]);
            if (n >= 64) {
                line[n] = '\0';
                ESP_LOGW(TAG, "%s", line);
                n = 0;
            }
        }
        if (n > 0) {
            line[n] = '\0';
            ESP_LOGW(TAG, "%s", line);
        }
    }
    ESP_LOGW(TAG, "@@HEXEND@@");
}
#endif

static usb_host_client_handle_t s_client = NULL;
static usb_device_handle_t s_fc_dev = NULL;
static usb_transfer_t *s_tx = NULL;
static usb_transfer_t *s_rx = NULL;
static uint8_t s_bulk_ep = 0;        /* bulk OUT：P4 → 飞控（视频） */
static uint8_t s_bulk_in_ep = 0;     /* bulk IN ：飞控 → P4（VQ 回复） */
static uint16_t s_ep_mps = 64;
static volatile bool s_fc_ready = false;
static volatile bool s_tx_done = false;

static void tx_done_cb(usb_transfer_t *t)
{
    (void)t;
    s_tx_done = true;
}

static void rx_submit(void);   /* 前向声明：飞控插入时立刻启动 IN 监听 */

/* 飞控接入/拔出事件（运行在 usb_host 客户端任务上下文） */
static void fc_client_event_cb(const usb_host_client_event_msg_t *msg, void *arg)
{
    (void)arg;
    if (msg->event == USB_HOST_CLIENT_EVENT_NEW_DEV) {
        if (s_fc_ready || s_fc_dev) return;
        if (usb_host_device_open(s_client, msg->new_dev.address, &s_fc_dev) != ESP_OK) {
            return;
        }
        // 解析配置描述符，找 CDC 数据接口（class 0x0A）的 bulk OUT 端点
        const usb_config_desc_t *cfg = NULL;
        if (usb_host_get_active_config_descriptor(s_fc_dev, &cfg) == ESP_OK) {
            const uint8_t *p = (const uint8_t *)cfg;
            const uint8_t *end = p + cfg->wTotalLength;
            int cur_class = -1;
            while (p + 2 <= end) {
                const uint8_t len = p[0], type = p[1];
                if (len < 2 || p + len > end) break;
                if (type == 0x04 && len >= 9) {
                    cur_class = p[5];
                } else if (type == 0x05 && len >= 7) {
                    const uint8_t addr = p[2], attr = p[3];
                    const uint16_t mps = p[4] | ((uint16_t)p[5] << 8);
                    if (cur_class == 0x0A && (attr & 0x03) == 0x02) {
                        if ((addr & 0x80) == 0) {
                            s_bulk_ep = addr;          /* OUT：视频下行 */
                            if (mps) s_ep_mps = mps;
                        } else {
                            s_bulk_in_ep = addr;       /* IN ：VQ 回复上行 */
                        }
                    }
                }
                p += len;
            }
        }
        if (s_bulk_ep) {
            usb_transfer_t *t = NULL;
            if (usb_host_transfer_alloc(2048, 0, &t) != ESP_OK) {
                ESP_LOGW(TAG, "发送缓冲分配失败");
                usb_host_device_close(s_client, s_fc_dev);
                s_fc_dev = NULL;
                return;
            }
            s_tx = t;

            /* bulk IN：接收飞控的 VQ 回复 */
            if (s_bulk_in_ep) {
                usb_transfer_t *r = NULL;
                if (usb_host_transfer_alloc(256, 0, &r) == ESP_OK) {
                    s_rx = r;
                } else {
                    ESP_LOGW(TAG, "接收缓冲分配失败，VQ 切档不可用");
                }
            }

            s_fc_ready = true;
            ESP_LOGI(TAG, "飞控 USB 已就绪 out=0x%02x in=0x%02x mps=%u",
                     s_bulk_ep, s_bulk_in_ep, s_ep_mps);
            /* 立刻启动 VQ 上行监听（飞控随时可能回复档位） */
            rx_submit();
        } else {
            ESP_LOGW(TAG, "设备无 CDC 数据端点，忽略");
            usb_host_device_close(s_client, s_fc_dev);
            s_fc_dev = NULL;
        }
    } else if (msg->event == USB_HOST_CLIENT_EVENT_DEV_GONE) {
        if (s_fc_dev && msg->dev_gone.dev_hdl == s_fc_dev) {
            s_fc_ready = false;
            s_fc_dev = NULL;
            s_bulk_ep = 0;
            s_bulk_in_ep = 0;
            s_rx = NULL;
            ESP_LOGW(TAG, "飞控 USB 断开");
        }
    }
}

/* USB 主机事件泵：设备枚举、传输完成都在这里分发 */
static void usb_client_task(void *arg)
{
    while (1) {
        usb_host_client_handle_events(s_client, portMAX_DELAY);
    }
}

static bool cdc_bridge_init(void)
{
    usb_host_config_t hcfg = {
        .skip_phy_setup = false,
        .intr_flags = ESP_INTR_FLAG_LEVEL1,
    };
    if (usb_host_install(&hcfg) != ESP_OK) {
        ESP_LOGW(TAG, "USB 主机栈安装失败");
        return false;
    }
    usb_host_client_config_t ccfg = {
        .is_synchronous = false,
        .max_num_event_msg = 5,
        .async = { .client_event_callback = fc_client_event_cb, .callback_arg = NULL },
    };
    if (usb_host_client_register(&ccfg, &s_client) != ESP_OK) {
        ESP_LOGW(TAG, "USB 客户端注册失败");
        return false;
    }
    if (xTaskCreatePinnedToCore(usb_client_task, "usb_host", 4096, NULL, 5, NULL, 0) != pdPASS) {
        ESP_LOGW(TAG, "USB 客户端任务创建失败");
        return false;
    }
    ESP_LOGI(TAG, "USB 主机就绪，等待飞控插入（VID 303A PID 1001）");
    return true;
}

/* ── VQ 轮询：P4 是 USB 主机，不能被动收命令，只能主动查 ──
 * 每 500ms 向飞控发 "?VQ\n"（借 USB-Serial-JTAG 的 CDC 日志通道），
 * 飞控回 "VQ:<fps>"，P4 解析后切档。
 * 用独立的日志串口而不是图传 bulk 端点，避免和视频数据混流。 */
static volatile int s_vq_hold_frames = 0;   /* 切档后需要重建编码器的标记 */

/* ── VQ 回复解析（走 USB CDC bulk IN，不是 JTAG 日志口）──
 * 飞控发 "VQ:<fps>\n"，这里逐字节攒行。 */
static char s_vq_line[16];
static int  s_vq_n = 0;

static void vq_feed(const uint8_t *b, int n)
{
    for (int i = 0; i < n; i++) {
        const uint8_t c = b[i];
        if (c == '\n' || c == '\r') {
            if (s_vq_n >= 4 && s_vq_line[0] == 'V' && s_vq_line[1] == 'Q' && s_vq_line[2] == ':') {
                int v = 0;
                for (int k = 3; k < s_vq_n; k++) {
                    if (s_vq_line[k] >= '0' && s_vq_line[k] <= '9') v = v * 10 + (s_vq_line[k] - '0');
                    else break;
                }
                if ((v == VQ_QUALITY || v == VQ_BALANCE || v == VQ_FAST) && v != s_target_fps) {
                    ESP_LOGW(TAG, "VQ 切档: %d -> %d fps", s_target_fps, v);
                    s_target_fps = v;
                    s_vq_hold_frames = 1;
                }
            }
            s_vq_n = 0;
        } else if (s_vq_n < (int)sizeof(s_vq_line) - 1) {
            s_vq_line[s_vq_n++] = (char)c;
        }
    }
}

static void rx_done_cb(usb_transfer_t *t);

/* 持续提交 IN 传输：飞控随时可能回 VQ */
static void rx_submit(void)
{
    if (!s_rx || !s_fc_dev || !s_bulk_in_ep) return;
    s_rx->device_handle = s_fc_dev;
    s_rx->bEndpointAddress = s_bulk_in_ep;
    s_rx->callback = rx_done_cb;
    s_rx->context = NULL;
    s_rx->num_bytes = s_rx->data_buffer_size;
    s_rx->timeout_ms = 0;
    if (usb_host_transfer_submit(s_rx) != ESP_OK) {
        ESP_LOGW(TAG, "IN 传输提交失败");
    }
}

static void rx_done_cb(usb_transfer_t *t)
{
    if (t->status == USB_TRANSFER_STATUS_COMPLETED && t->actual_num_bytes > 0) {
        vq_feed(t->data_buffer, t->actual_num_bytes);
    }
    /* 立即重新提交，保持常驻监听 */
    if (s_fc_ready) {
        rx_submit();
    }
}

/* 发送控制命令到飞控：用独立的 HV 帧类型 0x03。
 *   飞控 feed_byte 看到 0x03 就知道是控制帧，不会当成视频数据切段，
 *   也不会逐字节扫描视频流去误判成命令。
 *   典型负载："?VQ"（询问当前画质档位）。 */
static bool cdc_send_ctrl(const char *cmd)
{
    if (!s_fc_ready || !s_tx || !s_fc_dev) return false;
    const uint32_t len = (uint32_t)strlen(cmd);
    if (len == 0 || len > 32) return false;

    uint8_t hdr[8] = {
        'H', 'V', 0x03,
        (uint8_t)(len), (uint8_t)(len >> 8),
        (uint8_t)(len >> 16), (uint8_t)(len >> 24), 0
    };
    const uint8_t *chunks[2] = { hdr, (const uint8_t *)cmd };
    const uint32_t lens[2] = { sizeof(hdr), len };

    for (int c = 0; c < 2; c++) {
        uint32_t off = 0;
        while (off < lens[c]) {
            uint32_t n = lens[c] - off;
            if (n > 1024) n = 1024;
            memcpy(s_tx->data_buffer, chunks[c] + off, n);
            s_tx->num_bytes = (int)n;
            s_tx->device_handle = s_fc_dev;
            s_tx->bEndpointAddress = s_bulk_ep;
            s_tx->callback = tx_done_cb;
            s_tx->context = NULL;
            s_tx_done = false;
            if (usb_host_transfer_submit(s_tx) != ESP_OK) return false;
            const int64_t deadline = 200000;
            const int64_t t0 = esp_timer_get_time();
            while (!s_tx_done) {
                if (esp_timer_get_time() - t0 > deadline) return false;
                vTaskDelay(1);
            }
            off += n;
        }
    }
    return true;
}

static bool cdc_send_frame(const uint8_t *buf, uint32_t len)
{
    if (!s_fc_ready || !s_tx || !s_fc_dev) return false;

    // 单次 bulk 传输（超过端点 MPS 时栈自动拆包）
    const int64_t deadline = 1000000;   // 1 秒
    uint8_t hdr[8] = {
        'H', 'V', 0x02,
        (uint8_t)(len), (uint8_t)(len >> 8),
        (uint8_t)(len >> 16), (uint8_t)(len >> 24), 0
    };
    const uint8_t *chunks[2] = { hdr, buf };
    const uint32_t lens[2] = { sizeof(hdr), len };
    for (int c = 0; c < 2; c++) {
        uint32_t off = 0;
        while (off < lens[c]) {
            uint32_t n = lens[c] - off;
            if (n > 1024) n = 1024;
            memcpy(s_tx->data_buffer, chunks[c] + off, n);
            s_tx->num_bytes = (int)n;
            s_tx->device_handle = s_fc_dev;
            s_tx->bEndpointAddress = s_bulk_ep;
            s_tx->callback = tx_done_cb;
            s_tx->context = NULL;
            s_tx_done = false;
            if (usb_host_transfer_submit(s_tx) != ESP_OK) {
                return false;
            }
            const int64_t t0 = esp_timer_get_time();
            while (!s_tx_done) {
                if (esp_timer_get_time() - t0 > deadline) {
                    return false;
                }
                vTaskDelay(1);
            }
            off += n;
        }
    }
    return true;
}

static bool send_nal(const uint8_t *buf, uint32_t len)
{
    uint8_t hdr[8] = {
        'H', 'V', 0x02,
        (uint8_t)(len), (uint8_t)(len >> 8),
        (uint8_t)(len >> 16), (uint8_t)(len >> 24), 0
    };
    if (usb_serial_jtag_write_bytes(hdr, sizeof(hdr), pdMS_TO_TICKS(1000)) != sizeof(hdr)) {
        return false;
    }
    uint32_t sent = 0;
    while (sent < len) {
        uint32_t chunk = len - sent;
        if (chunk > SEND_CHUNK) chunk = SEND_CHUNK;
        int n = usb_serial_jtag_write_bytes(buf + sent, chunk, pdMS_TO_TICKS(2000));
        if (n <= 0) return false;
        sent += n;
    }
    return true;
}


/* ── 编码器创建/重建 ──
 * 切档（fps 变化）时销毁重建：esp_h264 的 fps 参数只在 open 时生效。
 * GOP=1：每帧都是独立 IDR，丢任何帧都不花屏（live_view.py 的核心逻辑）。
 * QP 22-40：与 p4-cam-1080p30 验证过的配置一致。 */
static esp_h264_enc_handle_t open_encoder(uint32_t w, uint32_t h, int fps)
{
    esp_h264_enc_cfg_hw_t c = {
        .pic_type = ESP_H264_RAW_FMT_RGB565_LE,
        .gop      = 1,
        .fps      = (uint32_t)fps,
        .res      = { .width = w, .height = h },
        .rc       = { .bitrate = TARGET_BITRATE, .qp_min = 22, .qp_max = 40 },
    };
    esp_h264_enc_handle_t handle = NULL;
    if (esp_h264_enc_hw_new(&c, &handle) != ESP_H264_ERR_OK) {
        return NULL;
    }
    if (esp_h264_enc_open(handle) != ESP_H264_ERR_OK) {
        esp_h264_enc_del(handle);
        return NULL;
    }
    return handle;
}

void app_main(void)
{
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ESP_ERROR_CHECK(nvs_flash_init());
    }

    ESP_LOGI(TAG, "=== ESP32-P4 OV5647 H.264 推流 ===");
    ESP_ERROR_CHECK(example_video_init());

    int fd = open(EXAMPLE_CAM_DEV_PATH, O_RDWR);
    if (fd < 0) {
        ESP_LOGE(TAG, "打开 %s 失败 errno=%d", EXAMPLE_CAM_DEV_PATH, errno);
        return;
    }

    struct v4l2_format fmt;
    memset(&fmt, 0, sizeof(fmt));
    fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    if (ioctl(fd, VIDIOC_G_FMT, &fmt) != 0) {
        ESP_LOGE(TAG, "VIDIOC_G_FMT 失败 errno=%d", errno);
        close(fd);
        return;
    }

    // 驱动默认出 1280x960（binning，全视场、低照度好），PPA 再缩到 800x600
    fmt.fmt.pix.width = SRC_WIDTH;
    fmt.fmt.pix.height = SRC_HEIGHT;
    if (ioctl(fd, VIDIOC_S_FMT, &fmt) != 0) {
        ESP_LOGW(TAG, "S_FMT %dx%d 失败 errno=%d，沿用默认分辨率", SRC_WIDTH, SRC_HEIGHT, errno);
        memset(&fmt, 0, sizeof(fmt));
        fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        ioctl(fd, VIDIOC_G_FMT, &fmt);
    }

    char cc[5];
    fourcc_str(fmt.fmt.pix.pixelformat, cc);
    const uint32_t width = fmt.fmt.pix.width;
    const uint32_t height = fmt.fmt.pix.height;
    const bool use_ppa = (width == SRC_WIDTH && height == SRC_HEIGHT);
    if (!use_ppa) {
        ESP_LOGW(TAG, "采集分辨率 %ux%u 不是 %dx%d，跳过 PPA，直接按原尺寸编码",
                 width, height, SRC_WIDTH, SRC_HEIGHT);
    }
    const uint32_t enc_w = use_ppa ? OUT_WIDTH : width;
    const uint32_t enc_h = use_ppa ? OUT_HEIGHT : height;
    ESP_LOGI(TAG, "采集格式: %ux%u %s -> 编码 %ux%u", width, height, cc, enc_w, enc_h);

    /* PPA 硬件缩放：1080p RGB565 -> 720p RGB565（输出缓冲需按 cache line 对齐） */
    ppa_client_handle_t ppa = NULL;
    uint8_t *ppa_buf = NULL;
    if (use_ppa) {
        ppa_client_config_t ppa_cfg = {
            .oper_type = PPA_OPERATION_SRM,
        };
        if (ppa_register_client(&ppa_cfg, &ppa) != ESP_OK) {
            ESP_LOGE(TAG, "PPA 客户端注册失败");
            return;
        }
        uint32_t cap = enc_w * enc_h * 2;
        ppa_buf = esp_h264_aligned_calloc(128, 1, cap, &cap, ESP_H264_MEM_SPIRAM);
        if (!ppa_buf) {
            ESP_LOGE(TAG, "PPA 输出缓冲分配失败");
            return;
        }
        ESP_LOGI(TAG, "PPA 缩放就绪: %ux%u -> %ux%u (x%.4f)",
                 PPA_CROP_W, PPA_CROP_H, enc_w, enc_h, (double)PPA_SCALE);
    }

    /* 硬件 H.264 编码器：直接吃 RGB565 */
    esp_h264_enc_handle_t enc = open_encoder(enc_w, enc_h, s_target_fps);
    if (!enc) {
        ESP_LOGE(TAG, "H.264 编码器创建失败");
        return;
    }
    ESP_LOGI(TAG, "H.264 编码器就绪: %ux%u %dfps %dbps (GOP=1)",
             enc_w, enc_h, s_target_fps, TARGET_BITRATE);

    uint32_t out_cap = enc_w * enc_h * 2;
    uint8_t *out_buf = esp_h264_aligned_calloc(16, 1, out_cap, &out_cap, ESP_H264_MEM_SPIRAM);
    if (!out_buf) {
        ESP_LOGE(TAG, "H.264 输出缓冲分配失败");
        return;
    }

    usb_serial_jtag_driver_config_t usb_cfg = {
        .tx_buffer_size = 32768,
        .rx_buffer_size = 256,
    };
    if (usb_serial_jtag_driver_install(&usb_cfg) != ESP_OK) {
        ESP_LOGE(TAG, "USB-Serial-JTAG 驱动安装失败");
        return;
    }

    const bool cdc_ok = cdc_bridge_init();


    struct v4l2_requestbuffers req;
    memset(&req, 0, sizeof(req));
    req.count = CAPTURE_BUFFERS;
    req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    req.memory = V4L2_MEMORY_MMAP;
    if (ioctl(fd, VIDIOC_REQBUFS, &req) < 0) {
        ESP_LOGE(TAG, "REQBUFS 失败 errno=%d", errno);
        return;
    }

    void *buffers[CAPTURE_BUFFERS] = { 0 };
    for (int i = 0; i < CAPTURE_BUFFERS; i++) {
        struct v4l2_buffer buf;
        memset(&buf, 0, sizeof(buf));
        buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        buf.memory = V4L2_MEMORY_MMAP;
        buf.index = i;
        if (ioctl(fd, VIDIOC_QUERYBUF, &buf) < 0) {
            ESP_LOGE(TAG, "QUERYBUF %d 失败", i);
            return;
        }
        buffers[i] = mmap(NULL, buf.length, PROT_READ | PROT_WRITE,
                          MAP_SHARED, fd, buf.m.offset);
        if (buffers[i] == MAP_FAILED) {
            ESP_LOGE(TAG, "mmap %d 失败", i);
            return;
        }
        ioctl(fd, VIDIOC_QBUF, &buf);
    }

    int type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    if (ioctl(fd, VIDIOC_STREAMON, &type) < 0) {
        ESP_LOGE(TAG, "STREAMON 失败 errno=%d", errno);
        return;
    }

    if (!cdc_ok) {
        ESP_LOGI(TAG, "等待电脑打开原生 USB 口（COM7）...");
        while (!usb_serial_jtag_is_connected()) {
            vTaskDelay(pdMS_TO_TICKS(500));
        }
    }
    ESP_LOGI(TAG, "开始 H.264 推流（USB日志=%d CDC桥=%d in_ep=0x%02x）",
             (int)usb_serial_jtag_is_connected(), (int)cdc_ok, s_bulk_in_ep);

    /* 启动 VQ 上行监听（USB CDC bulk IN） */
    rx_submit();

    int64_t stat_t0 = esp_timer_get_time();
    int frames = 0;
    uint32_t bytes = 0;
    int errors = 0;
    /* 限帧：与 live_view.py 同逻辑——累加式截止时间而不是固定间隔。
     * 固定间隔在 45fps 传感器上会量化退化成 22.5fps（隔帧丢）。
     * 累加式：next_us += 1000000/fps，误差不累积，帧率精确。 */
    int64_t next_us = 0;
    int64_t last_vq_ask = 0;

    while (1) {
        /* 每 500ms 问一次画质档位。
         * 必须在这个位置发：此时上一帧的 NAL 已经整段写完，
         * 飞控的 feed_byte 状态机处于 s_hdr_n==0，「?VQ\n」会被安全忽略，
         * 不会污染 s_seg[] 里的视频数据。 */
        {
            int64_t now_ask = esp_timer_get_time();
            if (now_ask - last_vq_ask > 500000) {
                last_vq_ask = now_ask;
                cdc_send_ctrl("?VQ");
            }
        }

        /* 切档：销毁旧编码器，用新 fps 重建 */
        if (s_vq_hold_frames) {
            s_vq_hold_frames = 0;
            int newfps = s_target_fps;
            if (enc) { esp_h264_enc_close(enc); esp_h264_enc_del(enc); enc = NULL; }
            enc = open_encoder(enc_w, enc_h, newfps);
            if (!enc) {
                ESP_LOGE(TAG, "切档重建编码器失败，恢复 %d fps", newfps);
                enc = open_encoder(enc_w, enc_h, VQ_FAST);
                s_target_fps = VQ_FAST;
            } else {
                ESP_LOGW(TAG, "编码器已切到 %d fps", newfps);
            }
            next_us = 0;   /* 重新对齐节奏 */
        }

        struct v4l2_buffer buf;
        memset(&buf, 0, sizeof(buf));
        buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        buf.memory = V4L2_MEMORY_MMAP;
        if (ioctl(fd, VIDIOC_DQBUF, &buf) < 0) {
            vTaskDelay(pdMS_TO_TICKS(10));
            continue;
        }

        /* 累加式限帧（live_view.py 同款逻辑） */
        {
            const int fps = s_target_fps;
            const int64_t period = 1000000LL / (fps > 0 ? fps : 30);
            int64_t now_us = esp_timer_get_time();
            if (next_us && now_us < next_us) {
                ioctl(fd, VIDIOC_QBUF, &buf);
                continue;
            }
            /* 落后超过 2 帧就重新对齐，避免突发追赶 */
            if (!next_us || now_us - next_us > period * 2) {
                next_us = now_us + period;
            } else {
                next_us += period;
            }
        }

        const void *enc_src = buffers[buf.index];
        if (use_ppa) {
            // 先让 PSRAM 里的旧数据失效，再由 PPA DMA 写入缩放结果
            esp_cache_msync(ppa_buf, enc_w * enc_h * 2, ESP_CACHE_MSYNC_FLAG_DIR_C2M);
            ppa_srm_oper_config_t srm = {
                .in = {
                    .buffer = buffers[buf.index],
                    .pic_w = width,
                    .pic_h = height,
                    .block_w = PPA_CROP_W,
                    .block_h = PPA_CROP_H,
                    .block_offset_x = PPA_OFF_X,
                    .block_offset_y = PPA_OFF_Y,
                    .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
                },
                .out = {
                    .buffer = ppa_buf,
                    .buffer_size = enc_w * enc_h * 2,
                    .pic_w = enc_w,
                    .pic_h = enc_h,
                    .srm_cm = PPA_SRM_COLOR_MODE_RGB565,
                },
                .rotation_angle = PPA_SRM_ROTATION_ANGLE_0,
                .scale_x = PPA_SCALE,
                .scale_y = PPA_SCALE,
                // 注意：这里不能开 rgb_swap！实测编码器的 RGB565_LE 期望的字节序
                // 恰好与 ISP 输出一致；开 swap 反而会导致手机画面红蓝颠倒
                .mode = PPA_TRANS_MODE_BLOCKING,
            };
            if (ppa_do_scale_rotate_mirror(ppa, &srm) != ESP_OK) {
                errors++;
                ioctl(fd, VIDIOC_QBUF, &buf);
                continue;
            }
            enc_src = ppa_buf;
        }

#if DUMP_FRAME_ENABLE
        static int dump_n = 0;
        dump_n++;
        if (dump_n == 25 || dump_n == 600) {
            ESP_LOGW(TAG, "@@DUMP %d@@", dump_n);
            dump_frame((const uint8_t *)enc_src, enc_w, enc_h);
        }
#endif

        esp_h264_enc_in_frame_t in = {
            .raw_data = { .buffer = (void *)enc_src, .len = enc_w * enc_h * 2 },
            .pts = (uint32_t)(esp_timer_get_time() / 1000),
        };
        esp_h264_enc_out_frame_t out = {
            .raw_data = { .buffer = out_buf, .len = out_cap },
        };

        esp_h264_err_t er = esp_h264_enc_process(enc, &in, &out);
        if (er == ESP_H264_ERR_OK && out.length > 0) {
            bool usb_ok = usb_serial_jtag_is_connected() && send_nal(out_buf, out.length);
            bool cdc_frame_ok = cdc_ok && cdc_send_frame(out_buf, out.length);
            if (usb_ok || cdc_frame_ok) {
                frames++;
                bytes += out.length;
            } else {
                errors++;
                vTaskDelay(pdMS_TO_TICKS(10));
            }
        } else {
            errors++;
        }

        ioctl(fd, VIDIOC_QBUF, &buf);

        int64_t now = esp_timer_get_time();
        if (now - stat_t0 >= 3000000) {
            double sec = (now - stat_t0) / 1000000.0;
            ESP_LOGI(TAG, "H.264 %.1f fps, %.2f Mbps, 最近 %u 字节, 错误 %d",
                     frames / sec, bytes * 8 / sec / 1e6,
                     (unsigned)out.length, errors);
            frames = 0;
            bytes = 0;
            errors = 0;
            stat_t0 = now;
        }
    }
}
