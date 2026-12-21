#include <Arduino.h>
#include <HWCDC.h>
#include <LittleFS.h>
#include <WiFi.h>
#include <esp_wifi.h>
#include <esp_partition.h>
#include <Espfc.hpp>
#include <Hal/FastCode.hpp>
#include <Hal/Platform.hpp>
#include <Hal/Task.hpp>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include "VideoBridge.h"
#include "driver/usb_serial_jtag.h"

// 板载 WS2812 全彩灯：DevKitC-1 v1.0 为 GPIO48；若板子是 v1.1（灯接 GPIO38）改这里
// 节奏：蓝色每 1.5 秒一次；绿色每 3 秒一次（3 秒周期：0ms 蓝 → 180ms 绿 → 1500ms 蓝）
#define STATUS_LED_PIN 48
#define STATUS_LED_CYCLE_MS 3000
#define STATUS_LED_PULSE_MS 120
#define STATUS_LED_GREEN_AT_MS 180
#define STATUS_LED_BLUE2_AT_MS 1500

// 控制台命令行处理（定义在下方 USB 桥区域），setup 里注册给 VideoBridge
static void serialLogHandleLine(const char* line);

#if defined(ESPFC_HAL_C_LINKAGE_ENTRY)
// esp8266 and pico expect C-style linkage
extern "C" void setup();
extern "C" void loop();
extern "C" void setup1();
extern "C" void loop1();
#endif

Espfc::Espfc espfc;

#if ESPFC_HAL_CORE_COUNT > 1
#if defined(ESPFC_HAL_FREE_RTOS)

// RTOS multicore, gyro loop is triggered by the hardware timer interrupt
using Hal::Task;

Task::Handle gyroTaskHandle = nullptr;

bool ISR_CODE_ATTR gyroTimerIsr(void* args)
{
  return Task::notifyFromIsr(gyroTaskHandle);
}

void gyroTask(void* pvParameters)
{
  gyroTaskHandle = Task::currentHandle();
  espfc.begin();
  g_wifiReady = true;   // WiFi AP 已在 espfc.begin() 内启动，图传任务可以建 socket 了
  printf("[ESPFC] gyro=%d accel=%d mag=%d baro=%d gps=%d rate=%dHz\n",
         (int)espfc.isGyroReady(), (int)espfc.isAccelReady(),
         (int)espfc.isMagReady(), (int)espfc.isBaroReady(),
         (int)espfc.isGpsReady(), espfc.gyroRate());
  fflush(stdout);
  bool timerOk = espfc.beginGyroTimer(gyroTimerIsr);
  if (!timerOk)
  {
    printf("[ESPFC] ERROR: gyro timer start failed\n");
    fflush(stdout);
  }
  while (true)
  {
    Task::waitNotify(); // wait for timer isr notification
    espfc.update(true);
  }
}

void pidTask(void* pvParameters)
{
  while (true)
  {
    // updateOther() returns 0 when the event queue is empty. Yield to the
    // core-0 idle task in that case so it can feed the task watchdog.
    if (!espfc.updateOther())
    {
      vTaskDelay(1);
    }
  }
}

// WiFi AP 连接事件日志：定位"能搜到但连不上/连上就断"的原因
static void wifiEvent(WiFiEvent_t event, WiFiEventInfo_t info)
{
  switch (event)
  {
    case ARDUINO_EVENT_WIFI_AP_START:
      printf("[WIFI] AP started, ip=%s\n", WiFi.softAPIP().toString().c_str());
      break;
    case ARDUINO_EVENT_WIFI_AP_STACONNECTED:
      printf("[WIFI] station connected mac=%02X:%02X:%02X:%02X:%02X:%02X\n",
             info.wifi_ap_staconnected.mac[0], info.wifi_ap_staconnected.mac[1],
             info.wifi_ap_staconnected.mac[2], info.wifi_ap_staconnected.mac[3],
             info.wifi_ap_staconnected.mac[4], info.wifi_ap_staconnected.mac[5]);
      break;
    case ARDUINO_EVENT_WIFI_AP_STAIPASSIGNED:
      printf("[WIFI] station got ip\n");
      break;
    case ARDUINO_EVENT_WIFI_AP_STADISCONNECTED:
      printf("[WIFI] station disconnected, reason=%d\n", (int)info.wifi_ap_stadisconnected.reason);
      break;
    case ARDUINO_EVENT_WIFI_AP_STOP:
      printf("[WIFI] AP stopped\n");
      break;
    default:
      break;
  }
  fflush(stdout);
}

void setup()
{
  // Do NOT call disableCore0WDT() here: on Arduino core 3.x it only removes
  // the core-0 idle task from the task WDT, whose idle hook then logs
  // "esp_task_wdt_reset: task not found" every few milliseconds.
  WiFi.onEvent(wifiEvent);
  Serial.begin(115200);

  // 飞行日志文件系统：首次使用或分区表刚变更时需要格式化
  {
    // 打印实际分区表，确认 storage 分区是否真的写进了芯片
    esp_partition_iterator_t it = esp_partition_find(ESP_PARTITION_TYPE_ANY, ESP_PARTITION_SUBTYPE_ANY, NULL);
    for (; it != NULL; it = esp_partition_next(it))
    {
      const esp_partition_t* p = esp_partition_get(it);
      printf("[PART] %s type=%d sub=%d off=0x%X size=0x%X\n", p->label, (int)p->type, (int)p->subtype,
             (unsigned)p->address, (unsigned)p->size);
    }
    esp_partition_iterator_release(it);
    fflush(stdout);
  }

  if (!LittleFS.begin(false, "/littlefs", 10, "storage"))
  {
    printf("[LOG] LittleFS mount failed, formatting...\n");
    fflush(stdout);
    if (LittleFS.begin(true, "/littlefs", 10, "storage"))
    {
      printf("[LOG] formatted ok\n");
    }
    else
    {
      printf("[LOG] format failed, flight log disabled\n");
    }
    fflush(stdout);
  }
  printf("[LOG] fs total=%u used=%u\n", (unsigned)LittleFS.totalBytes(), (unsigned)LittleFS.usedBytes());
  fflush(stdout);

  espfc.load();
  videoBridgeBegin();
  // USB 接收字节归 VideoBridge，控制台命令行（LIST/DUMP）通过行回调进来
  videoBridgeSetLineHandler(serialLogHandleLine);
  Task::create(gyroTask, "gyroTask", 8192, nullptr, Task::Priority::High, 1);
  // pidTask（PID 计算+电机输出）绝不能低于图传任务！Task::Priority::Low 映射为
  // FreeRTOS 优先级 1，而图传 SPI 任务是 2、遥控 UDP 是 3——视频满载时 pidTask
  // 被挤到无法按时输出电机指令，会导致起飞乱冲、倒扣（2026-11-26 实测坠机）。
  // 提到 10：高于所有业务任务（3/2/1），低于 WiFi(23)/lwIP(18) 但它们是短促让出型
  xTaskCreatePinnedToCore(pidTask, "pidTask", 8192, nullptr, 10, nullptr, 0);
  // Keep the Arduino loop task alive: it feeds the task watchdog. Deleting it
  // causes "esp_task_wdt_reset: task not found" and a boot loop on core 3.x.
}

// 飞行日志：解锁即开始记录，上锁时关闭文件；文件保存在 Flash，手机浏览器可下载
static File g_log;
static bool g_logOpen = false;
static uint32_t g_logFlush = 0;

static void flightLogTick(uint32_t now)
{
  const bool armed = espfc.isArmed();

  if (armed && !g_logOpen)
  {
    // 只保留最近 3 份"非空"飞行日志：0 字节残留文件不占名额直接删。
    // 修复：之前按索引从大到小保留 3 个，0 字节的旧残留(030~032)把
    // 名额占满，导致每次解锁前把最新的真实日志删掉。
    int kept = 0;
    char delPath[32];
    for (int i = 999; i >= 0; i--)
    {
      snprintf(delPath, sizeof(delPath), "/flight_%03d.csv", i);
      if (!LittleFS.exists(delPath)) continue;
      File df = LittleFS.open(delPath, FILE_READ);
      const bool empty = !df || df.size() == 0;
      df.close();
      if (empty || kept >= 3)
      {
        LittleFS.remove(delPath);
      }
      else
      {
        kept++;
      }
    }
    if (kept > 3)
    {
      printf("[LOG] removed %d old logs, used=%u/%u\n", kept - 3,
             (unsigned)LittleFS.usedBytes(), (unsigned)LittleFS.totalBytes());
      fflush(stdout);
    }

    int idx = 0;
    char path[32];
    do
    {
      snprintf(path, sizeof(path), "/flight_%03d.csv", idx);
      idx++;
    } while (LittleFS.exists(path) && idx < 1000);

    g_log = LittleFS.open(path, FILE_WRITE);
    g_logOpen = (bool)g_log;
    if (g_logOpen)
    {
      g_log.print("ms,armed,gx,gy,gz,sx,sy,sz,ox,oy,oz,ir,ip,it,iy,m0,m1,m2,m3,alt,vario,sats\n");
      printf("[LOG] recording %s\n", path);
    }
    else
    {
      printf("[LOG] open %s failed\n", path);
    }
    fflush(stdout);
  }

  if (g_logOpen && armed)
  {
    char line[192];
    const int n = espfc.logFlight(now, line, sizeof(line));
    if (n > 0) g_log.print(line);
    if (now - g_logFlush >= 1000)
    {
      g_logFlush = now;
      g_log.flush();
    }
  }
  else if (g_logOpen)
  {
    g_log.flush();
    g_log.close();
    g_logOpen = false;
    printf("[LOG] closed, used=%u\n", (unsigned)LittleFS.usedBytes());
    fflush(stdout);
  }
}

// 全彩灯心跳：蓝 1.5 秒一次、绿 3 秒一次
enum StatusLedColor
{
  STATUS_LED_OFF,
  STATUS_LED_BLUE,
  STATUS_LED_GREEN,
};

// 串口日志导出：电脑发送 DUMP 回车，飞控把 Flash 里的 CSV 全部打印到 USB 串口
// 注意：本板 USBMode=hwcdc，USB 串口对象是 HWCDCSerial
#if defined(HWCDC_SERIAL_IS_DEFINED) && HWCDC_SERIAL_IS_DEFINED
#define HHS_USB HWCDCSerial
#else
#define HHS_USB Serial
#endif

// 控制台命令行处理：由 VideoBridge 的 USB 接收任务回调（USB 口同时是
// 视频通道和控制台，字节归 VideoBridge 读，这里只处理完整的 ASCII 行）
static void serialLogHandleLine(const char* line)
{
  String g_serialCmd = String(line);
  g_serialCmd.trim();
  if (g_serialCmd.startsWith("SPEED") || g_serialCmd.startsWith("FSRD"))
  {
    // 基准测试：SPEED=纯 USB 发送 64KB，FSRD=纯 LittleFS 顺序读 256KB（不发送）
    if (g_serialCmd.startsWith("SPEED"))
    {
      static uint8_t sbuf[1024];
      memset(sbuf, 'x', sizeof(sbuf));
      const int64_t t0 = esp_timer_get_time();
      for (int i = 0; i < 64; i++)
        usb_serial_jtag_write_bytes(sbuf, sizeof(sbuf), pdMS_TO_TICKS(100));
      const int64_t dt = esp_timer_get_time() - t0;
      printf("SPEED 64KB in %lld us = %lld KB/s\r\n", dt, (long long)(64 * 1000000LL / (dt / 1000 + 1)) / 1000);
      fflush(stdout);
    }
    else
    {
      File root = LittleFS.open("/");
      File f = root.openNextFile();
      while (f)
      {
        if (String(f.name()).endsWith(".csv") && f.size() > 100000)
        {
          static uint8_t fbuf[1024];
          const int64_t t1 = esp_timer_get_time();
          size_t got = 0;
          while (got < 256 * 1024 && f.available())
          {
            const size_t rd = f.read(fbuf, sizeof(fbuf));
            if (!rd) break;
            got += rd;
            if ((got / 1024) % 32 == 0) vTaskDelay(1);
          }
          const int64_t dt1 = esp_timer_get_time() - t1;
          printf("FSRD %uKB in %lld us = %lld KB/s\r\n", (unsigned)(got / 1024), dt1,
                 (long long)((got / 1024) * 1000000LL / (dt1 / 1000 + 1)) / 1000);
          fflush(stdout);
          break;
        }
        f = root.openNextFile();
      }
      f.close();
      root.close();
    }
    printf("===BENCH DONE===\r\n");
    fflush(stdout);
    return;
  }
  if (g_serialCmd.startsWith("STATS"))
  {
    // 机上统计：USB 吞吐只剩 ~150B/s，全量 DUMP 不现实。
    // 在板上按 2 秒桶聚合整份日志，只回传每桶一行的摘要（电机 min/max、
    // PID 输出、陀螺、油门、饱和计数），几 KB 就能完成翻机诊断。
    String target = g_serialCmd.substring(5);
    target.trim();
    // STATS <file> [stride]：stride=N 时每 N 个 2 秒桶只输出一个。
    // USB 串口实测只有 ~150B/s，整份日志（几十个桶）要读一分多钟并且会
    // 触发空闲任务看门狗重启；抽样后几秒就能拿到趋势。
    int stride = 1;
    {
      const int sp = target.lastIndexOf(' ');
      if (sp > 0)
      {
        stride = atoi(target.substring(sp + 1).c_str());
        target = target.substring(0, sp);
        target.trim();
      }
      if (stride < 1) stride = 1;
      if (stride > 60) stride = 60;
    }
    videoBridgeSetStatsMute(true);
    videoBridgeSetDumpBoost(true);
    File root = LittleFS.open("/");
    File f = root.openNextFile();
    while (f)
    {
      const String n = String(f.name());
      if (!f.isDirectory() && n.endsWith(".csv") && (target.length() == 0 || String(f.name()) == target || n == target))
      {
        printf("===STATS %s %u===\r\n", n.c_str(), (unsigned)f.size());
        fflush(stdout);
        char row[256];
        int c[22];
        int64_t sum[19];
        int mn[4], mx[4];
        int gmn[2], gmx[2];
        uint32_t bucketStart = 0;
        int rows = 0, sat = 0, buckets = 0;
        bool haveRow = false;
        // 输出一桶摘要。列定义：
        //   ms,行数, gx,gxMin,gxMax, gy,gyMin,gyMax, 目标横滚,目标俯仰,
        //   输出横滚,输出俯仰,输出偏航, 偏航积分, 油门, 高度,
        //   m0min,m0max,m1min,m1max,m2min,m2max,m3min,m3max, 饱和数
        // 陀螺加 min/max：振荡时均值恒为 0，只有振幅能看出"摆多大"。
        // 加输出偏航/偏航积分：用于识别"偏航积分吃掉姿态电机行程"的故障。
        auto printBucket = [&](bool force) {
          if (rows <= 0) return;
          const bool emit = force || stride <= 1 || (buckets % stride) == 0;
          buckets++;
          if (!emit) return;
          printf("S:%u,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d\r\n",
                 (unsigned)bucketStart, rows,
                 (int)(sum[0] / rows), gmn[0], gmx[0],
                 (int)(sum[1] / rows), gmn[1], gmx[1],
                 (int)(sum[3] / rows), (int)(sum[4] / rows),
                 (int)(sum[6] / rows), (int)(sum[7] / rows),
                 (int)(sum[8] / rows), (int)(sum[12] / rows),
                 (int)(sum[11] / rows), (int)(sum[17] / rows),
                 mn[0], mx[0], mn[1], mx[1], mn[2], mx[2], mn[3], mx[3], sat);
          fflush(stdout);
          // 每个桶都必须让出 CPU：USB 串口实测只有几百 B/s，一行摘要要几百毫秒。
          // 原来攒 8 个桶才让出一次 = 连续 6 秒以上饿死 CPU0 的空闲任务，
          // 实测读大日志时必现 task_wdt 触发、飞控直接重启。
          vTaskDelay(1);
        };
        while (f.available())
        {
          const int len = f.readBytesUntil('\n', row, sizeof(row) - 1);
          if (len <= 0) break;
          row[len] = 0;
          // 解析 22 列
          int cnt = 0;
          char *p = row;
          while (cnt < 22)
          {
            char *endp;
            const long v = strtol(p, &endp, 10);
            if (endp == p) break;
            c[cnt++] = (int)v;
            p = endp;
            if (*p == ',') p++;
            else break;
          }
          if (cnt < 22 || c[1] != 1) continue;   // 只统计解锁中的行
          if (!haveRow) { bucketStart = (uint32_t)c[0]; haveRow = true; }
          if ((uint32_t)c[0] - bucketStart >= 2000 || rows == 0)
          {
            printBucket(false);
            for (int i = 0; i < 19; i++) sum[i] = 0;
            for (int i = 0; i < 4; i++) { mn[i] = 32767; mx[i] = -32768; }
            for (int i = 0; i < 2; i++) { gmn[i] = 32767; gmx[i] = -32768; }
            sat = 0;
            rows = 0;
            bucketStart = (uint32_t)c[0];
          }
          for (int i = 2; i <= 20; i++) sum[i - 2] += c[i];   // 列 2..20（gyro..alt）
          for (int i = 0; i < 4; i++)
          {
            const int m = c[15 + i];
            if (m < mn[i]) mn[i] = m;
            if (m > mx[i]) mx[i] = m;
          }
          for (int i = 0; i < 2; i++)
          {
            const int g = c[2 + i];
            if (g < gmn[i]) gmn[i] = g;
            if (g > gmx[i]) gmx[i] = g;
          }
          if (abs(c[8]) >= 950 || abs(c[9]) >= 950) sat++;
          rows++;
          if ((rows & 2047) == 0) vTaskDelay(1);   // 顺序读大文件也要定期让出
        }
        // 最后一个桶
        printBucket(true);
        printf("===END===\r\n===DONE===\r\n");
        fflush(stdout);
        break;
      }
      f = root.openNextFile();
    }
    f.close();
    root.close();
    videoBridgeSetDumpBoost(false);
    videoBridgeSetStatsMute(false);
    return;
  }
  if (g_serialCmd.startsWith("LIST") || g_serialCmd.startsWith("DUMP") || g_serialCmd.startsWith("TAIL"))
  {
    const bool dump = g_serialCmd.startsWith("DUMP");
    const bool tail = g_serialCmd.startsWith("TAIL");
    // TAIL <name> <kb>: 只导文件末尾 kb KB（崩溃分析通常只需要最后几秒）
    String target = g_serialCmd.substring(4);
    target.trim();               // 必须先去掉命令名后的空格，再拆参数
    long tailKb = 64;
    long backKb = 0;             // 从文件末尾往回跳过的 KB（取文件中部窗口用）
    if (tail)
    {
      const int sp = target.indexOf(' ');
      if (sp > 0)
      {
        String rest = target.substring(sp + 1);
        target = target.substring(0, sp);
        target.trim();
        const int sp2 = rest.indexOf(' ');
        if (sp2 > 0)
        {
          backKb = atol(rest.substring(sp2 + 1).c_str());
          rest = rest.substring(0, sp2);
        }
        tailKb = atol(rest.c_str());
        if (tailKb < 8) tailKb = 8;
        if (tailKb > 1024) tailKb = 1024;
        if (backKb < 0) backKb = 0;
      }
    }
    File root = LittleFS.open("/");
    File f = root.openNextFile();
    while (f)
    {
      const String n = String(f.name());
      if (!f.isDirectory() && n.endsWith(".csv"))
      {
        String base = n;
        if (base.startsWith("/")) base = base.substring(1);
        const bool match = target.length() == 0 || base == target;
        if (match)
        {
          printf("===FILE %s %u===\r\n", base.c_str(), (unsigned)f.size());
          fflush(stdout);
          if (dump || tail)
          {
            videoBridgeSetStatsMute(true);   // 导出期间屏蔽 VB 统计打印
            videoBridgeSetDumpBoost(true);   // 导出期间临时提权，否则被 pidTask 饿死
            size_t skip = 0;
            if (tail)
            {
              const long endKb = (long)f.size() / 1024L;
              long from = endKb - tailKb - backKb;   // 窗口起点（KB）
              if (from < 0) from = 0;
              skip = (size_t)from * 1024UL;
            }
            f.seek(skip);
            uint8_t buf[1024];
            int chunks = 0;
            while (f.available())
            {
              const size_t rd = f.read(buf, sizeof(buf));
              if (!rd) break;
              // 直接走 usb_serial_jtag 驱动发送：VideoBridge 已安装该驱动，
              // 走 HWCDC 的写入会和驱动争抢外设，实测吞吐只有 ~600B/s
              usb_serial_jtag_write_bytes(buf, rd, pdMS_TO_TICKS(100));
              // 大文件连续发送会长时间占用任务触发看门狗，定期让出。
              // 上限从 32KB 收紧到 8KB：串口很慢时一次 1KB 写入可能要上百毫秒，
              // 32KB 不让出足以饿死 CPU0 空闲任务导致飞控重启。
              if ((++chunks & 7) == 0) vTaskDelay(1);
            }
            videoBridgeSetDumpBoost(false);
            videoBridgeSetStatsMute(false);
            printf("\r\n===END===\r\n");
            fflush(stdout);
          }
        }
      }
      f = root.openNextFile();
    }
    root.close();
    printf("===DONE===\r\n");
    fflush(stdout);
  }
}

static void serialLogCommand()
{
  // 字节读取已由 VideoBridge 负责（避免两个读者抢 USB-Serial-JTAG 的 RX FIFO），
  // 这里保留为空以兼容旧的 loop 调用点
}

void loop()
{
  static uint32_t cycleStart = 0;
  static StatusLedColor shown = STATUS_LED_OFF;

  uint32_t now = millis();
  uint32_t t = now - cycleStart;
  if (t >= STATUS_LED_CYCLE_MS)
  {
    cycleStart = now;
    t = 0;
  }

  StatusLedColor want = STATUS_LED_OFF;
  if (t < STATUS_LED_PULSE_MS ||
      (t >= STATUS_LED_BLUE2_AT_MS && t < STATUS_LED_BLUE2_AT_MS + STATUS_LED_PULSE_MS))
  {
    want = STATUS_LED_BLUE;
  }
  else if (t >= STATUS_LED_GREEN_AT_MS && t < STATUS_LED_GREEN_AT_MS + STATUS_LED_PULSE_MS)
  {
    want = STATUS_LED_GREEN;
  }

  if (want != shown)
  {
    if (want == STATUS_LED_BLUE)
      rgbLedWrite(STATUS_LED_PIN, 0, 0, 80);
    else if (want == STATUS_LED_GREEN)
      rgbLedWrite(STATUS_LED_PIN, 0, 80, 0);
    else
      rgbLedWrite(STATUS_LED_PIN, 0, 0, 0);
    shown = want;
  }

  // 调试期每 5 秒打印一次传感器状态，接 USB 串口即可看到气压计/GPS/磁力计数据
  static uint32_t lastStatus = 0;
  if (now - lastStatus >= 5000)
  {
    lastStatus = now;
    printf("[ESPFC] baro=%d press=%dPa alt=%dcm vario=%dcm/s gps=%d fix=%d sats=%d mag=%d/%d/%d wifi_sta=%d heap=%u\n",
           (int)espfc.isBaroReady(), espfc.baroPressure(), espfc.baroAltitude10() * 10,
           espfc.baroVario100(),
           (int)espfc.isGpsReady(), (int)espfc.isGpsFix(), espfc.gpsSats(),
           espfc.magX(), espfc.magY(), espfc.magZ(),
           (int)WiFi.softAPgetStationNum(), (unsigned)ESP.getFreeHeap());
    // 手机链路质量：RSSI + 协商的 11b/g/n，用来判断图传吞吐低是信号问题还是 TCP 窗口问题
    {
      wifi_sta_list_t slist = {};
      if (esp_wifi_ap_get_sta_list(&slist) == ESP_OK)
      {
        for (int i = 0; i < slist.num; i++)
        {
          printf("[WIFI] sta rssi=%d phy 11b=%d 11g=%d 11n=%d\n",
                 (int)slist.sta[i].rssi, (int)slist.sta[i].phy_11b,
                 (int)slist.sta[i].phy_11g, (int)slist.sta[i].phy_11n);
        }
      }
    }
    fflush(stdout);
  }
  // 偏航诊断：解锁后每 200ms 打印一次，用地面手拧机身即可判断方向是否正确
  static uint32_t lastYaw = 0;
  if (espfc.isArmed() && now - lastYaw >= 200)
  {
    lastYaw = now;
    printf("[YAW] gyro=%d sp=%d out=%d m=%d,%d,%d,%d\n",
           (int)espfc.gyroYawDeg(), (int)espfc.setpointYawDeg(),
           (int)(espfc.outputYaw() * 1000.f),
           espfc.motorUs(0), espfc.motorUs(1), espfc.motorUs(2), espfc.motorUs(3));
    fflush(stdout);
  }

  flightLogTick(now);
  serialLogCommand();

  vTaskDelay(pdMS_TO_TICKS(20));
}

#elif defined(ESPFC_HAL_MULTI_CORE_RP2040)

bool core1_separate_stack = true;
volatile bool setup_done = false;

// RP2040 multicore
// TODO: https://emalliab.wordpress.com/2021/04/18/raspberry-pi-pico-arduino-core-and-timers/
void setup()
{
  espfc.load();
  espfc.begin();
  setup_done = true;
}

void loop()
{
  espfc.update();
}

void setup1()
{
  while (!setup_done)
    ;
}

void loop1()
{
  espfc.updateOther();
}

#else
#error "No RTOS defined for multicore board"
#endif

#else

// single core
void setup()
{
  espfc.load();
  espfc.begin();
}

void loop()
{
  espfc.update();
  espfc.updateOther();
}

#endif
