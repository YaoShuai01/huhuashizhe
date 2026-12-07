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
    // 只保留最近 3 份飞行日志：开录前把更旧的都删掉，防止分区写满
    // 导致本次飞行写入失败（0 字节文件，坠机数据全丢）
    int kept = 0;
    char delPath[32];
    // 先从新到旧数出最近 3 份（索引大的是新的）
    for (int i = 999; i >= 0; i--)
    {
      snprintf(delPath, sizeof(delPath), "/flight_%03d.csv", i);
      if (LittleFS.exists(delPath))
      {
        kept++;
        if (kept > 3) LittleFS.remove(delPath);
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
        uint32_t bucketStart = 0;
        int rows = 0, sat = 0, buckets = 0;
        bool haveRow = false;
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
            if (rows > 0)
            {
              // 输出上一桶：ms,行数,gyroR,gyroP,gyroY,spR,spP,outR,outP,油门,
              // m0min,m0max,m1min,m1max,m2min,m2max,m3min,m3max,饱和数
              // sum[k] 对应 c[k+2]：gx=0 gy=1 gz=2 sx=3 sy=4 sz=5 ox=6 oy=7 oz=8
              // ir=9 ip=10 it=11 iy=12 m0..m3=13..16 alt=17 vario=18
              printf("S:%u,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d\r\n",
                     (unsigned)bucketStart, rows,
                     (int)(sum[0] / rows), (int)(sum[1] / rows), (int)(sum[2] / rows),
                     (int)(sum[3] / rows), (int)(sum[4] / rows),
                     (int)(sum[6] / rows), (int)(sum[7] / rows),
                     (int)(sum[11] / rows),
                     mn[0], mx[0], mn[1], mx[1], mn[2], mx[2], mn[3], mx[3], sat);
              buckets++;
              if ((buckets & 7) == 0) { fflush(stdout); vTaskDelay(1); }
            }
            for (int i = 0; i < 19; i++) sum[i] = 0;
            for (int i = 0; i < 4; i++) { mn[i] = 32767; mx[i] = -32768; }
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
          if (abs(c[8]) >= 950 || abs(c[9]) >= 950) sat++;
          rows++;
        }
        // 最后一个桶
        if (rows > 0)
        {
          printf("S:%u,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d\r\n",
                 (unsigned)bucketStart, rows,
                 (int)(sum[0] / rows), (int)(sum[1] / rows), (int)(sum[2] / rows),
                 (int)(sum[3] / rows), (int)(sum[4] / rows),
                 (int)(sum[6] / rows), (int)(sum[7] / rows),
                 (int)(sum[11] / rows),
                 mn[0], mx[0], mn[1], mx[1], mn[2], mx[2], mn[3], mx[3], sat);
        }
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
    String target = g_serialCmd.substring(tail ? 4 : 4);
    long tailKb = 64;
    if (tail)
    {
      const int sp = target.indexOf(' ');
      if (sp > 0)
      {
        tailKb = atol(target.substring(sp + 1).c_str());
        if (tailKb < 8) tailKb = 8;
        if (tailKb > 1024) tailKb = 1024;
        target = target.substring(0, sp);
      }
    }
    target.trim();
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
            if (tail && (long)f.size() > tailKb * 1024L)
              skip = f.size() - (size_t)tailKb * 1024UL;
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
              // 大文件连续发送会长时间占用任务触发看门狗，定期让出
              if ((++chunks & 31) == 0) vTaskDelay(1);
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
