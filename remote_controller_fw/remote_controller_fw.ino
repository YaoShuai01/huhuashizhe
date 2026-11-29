/*
 * 护花使者 遥控器固件 - 双摇杆 + 9按键 测试
 * 硬件：ESP32-S3 DevKitC-1 + 0.96寸 SSD1306 128x64 SPI 黄蓝双色 OLED + 左右摇杆 + 9个微动按钮
 * OLED接线：SCK=GPIO12, MOSI=GPIO11, RES=GPIO14, DC=GPIO13, CS=GPIO10, VCC=3V3
 * 左摇杆接线：X(横滚)=GPIO1, Y(俯仰)=GPIO2, 电位器两端=3V3/GND
 * 右摇杆接线：X(偏航)=GPIO4, Y(油门)=GPIO5, 电位器两端=3V3/GND
 * 按键接线（对地，按下LOW，内部上拉）：
 *   B1俯仰+=GPIO15, B2俯仰-=GPIO16, B3横滚+=GPIO17, B4横滚-=GPIO18, B5偏航+=GPIO21,
 *   B6偏航-=GPIO38, B7喷洒+=GPIO39, B8喷洒-=GPIO40, B9喷洒启停=GPIO41
 * 蜂鸣器接线：无源蜂鸣器 + 极=GPIO42（2700Hz 方波驱动，未接100Ω限流电阻），- 极=GND
 * 说明：黄蓝双色屏硬件分区——第0~15行（页0~1）点亮为黄色，第16~63行（页2~7）点亮为蓝色
 * 自包含 SSD1306 驱动，不依赖第三方库
 */

#include <Arduino.h>
#include <SPI.h>

// ---------------- OLED 引脚定义（按正式接线表，禁止随意改动） ----------------
#define PIN_OLED_SCK  12
#define PIN_OLED_MOSI 11
#define PIN_OLED_CS   10
#define PIN_OLED_DC   13
#define PIN_OLED_RST  14

// ---------------- 左摇杆引脚定义（按正式接线表） ----------------
#define PIN_STICK_LX  1    // 左摇杆 横滚 X 轴中点，ADC1_CH0
#define PIN_STICK_LY  2    // 左摇杆 俯仰 Y 轴中点，ADC1_CH1

// ---------------- 右摇杆引脚定义（按正式接线表） ----------------
#define PIN_STICK_RX  4    // 右摇杆 偏航 X 轴中点，ADC1_CH3
#define PIN_STICK_RY  5    // 右摇杆 油门 Y 轴中点，ADC1_CH4

// ---------------- 按键引脚定义（按正式接线表，对地，按下LOW，内部上拉） ----------------
const uint8_t BTN_PIN[9]   = {15, 16, 17, 18, 21, 38, 39, 40, 41};
const char    *BTN_NAME[9] = {"B1 俯仰+", "B2 俯仰-", "B3 横滚+", "B4 横滚-",
                              "B5 偏航+", "B6 偏航-", "B7 喷洒+", "B8 喷洒-", "B9 喷洒启停"};
static bool btnState[9];        // 当前是否按下
static uint32_t btnLastChange[9];  // 消抖时间戳

// ---------------- 无源蜂鸣器（实测确认：需 2700Hz 方波驱动，直流电平不响） ----------------
// 注意：LEDC 信号挂到引脚后会旁路普通 digitalWrite，用完必须 detach 才能拉低引脚
#define PIN_BUZZER 42
#define BUZZER_TONE_HZ 2700
static uint32_t beepUntil = 0;

static void buzzerOff() {
  ledcWriteTone(PIN_BUZZER, 0);
  ledcDetach(PIN_BUZZER);
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
}

static void beep(uint16_t ms) {
  ledcAttach(PIN_BUZZER, BUZZER_TONE_HZ, 10);
  ledcWriteTone(PIN_BUZZER, BUZZER_TONE_HZ);
  beepUntil = millis() + ms;
}

static void beepUpdate() {
  if (beepUntil != 0 && millis() >= beepUntil) {
    buzzerOff();
    beepUntil = 0;
  }
}

#define ADC_MAX   4095
#define AVG_N     8        // 过采样平均次数，配合100nF电容抑制抖动

// ---------------- 屏幕参数 ----------------
#define SCR_W   128
#define SCR_H   64
#define BUF_SIZE (SCR_W * SCR_H / 8)
#define YELLOW_ROWS 16

static uint8_t frameBuf[BUF_SIZE];

// ---------------- 5x7 ASCII 字库（ASCII 32~126） ----------------
static const uint8_t FONT5X7[][5] = {
  {0x00,0x00,0x00,0x00,0x00}, // ' '
  {0x00,0x00,0x5F,0x00,0x00}, // !
  {0x00,0x07,0x00,0x07,0x00}, // "
  {0x14,0x7F,0x14,0x7F,0x14}, // #
  {0x24,0x2A,0x7F,0x2A,0x12}, // $
  {0x23,0x13,0x08,0x64,0x62}, // %
  {0x36,0x49,0x55,0x22,0x50}, // &
  {0x00,0x05,0x03,0x00,0x00}, // '
  {0x00,0x1C,0x22,0x41,0x00}, // (
  {0x00,0x41,0x22,0x1C,0x00}, // )
  {0x08,0x2A,0x1C,0x2A,0x08}, // *
  {0x08,0x08,0x3E,0x08,0x08}, // +
  {0x00,0x50,0x30,0x00,0x00}, // ,
  {0x08,0x08,0x08,0x08,0x08}, // -
  {0x00,0x60,0x60,0x00,0x00}, // .
  {0x20,0x10,0x08,0x04,0x02}, // /
  {0x3E,0x51,0x49,0x45,0x3E}, // 0
  {0x00,0x42,0x7F,0x40,0x00}, // 1
  {0x42,0x61,0x51,0x49,0x46}, // 2
  {0x21,0x41,0x45,0x4B,0x31}, // 3
  {0x18,0x14,0x12,0x7F,0x10}, // 4
  {0x27,0x45,0x45,0x45,0x39}, // 5
  {0x3C,0x4A,0x49,0x49,0x30}, // 6
  {0x01,0x71,0x09,0x05,0x03}, // 7
  {0x36,0x49,0x49,0x49,0x36}, // 8
  {0x06,0x49,0x49,0x29,0x1E}, // 9
  {0x00,0x36,0x36,0x00,0x00}, // :
  {0x00,0x56,0x36,0x00,0x00}, // ;
  {0x00,0x08,0x14,0x22,0x41}, // <
  {0x14,0x14,0x14,0x14,0x14}, // =
  {0x41,0x22,0x14,0x08,0x00}, // >
  {0x02,0x01,0x51,0x09,0x06}, // ?
  {0x32,0x49,0x79,0x41,0x3E}, // @
  {0x7E,0x11,0x11,0x11,0x7E}, // A
  {0x7F,0x49,0x49,0x49,0x36}, // B
  {0x3E,0x41,0x41,0x41,0x22}, // C
  {0x7F,0x41,0x41,0x22,0x1C}, // D
  {0x7F,0x49,0x49,0x49,0x41}, // E
  {0x7F,0x09,0x09,0x01,0x01}, // F
  {0x3E,0x41,0x41,0x51,0x32}, // G
  {0x7F,0x08,0x08,0x08,0x7F}, // H
  {0x00,0x41,0x7F,0x41,0x00}, // I
  {0x20,0x40,0x41,0x3F,0x01}, // J
  {0x7F,0x08,0x14,0x22,0x41}, // K
  {0x7F,0x40,0x40,0x40,0x40}, // L
  {0x7F,0x02,0x04,0x02,0x7F}, // M
  {0x7F,0x04,0x08,0x10,0x7F}, // N
  {0x3E,0x41,0x41,0x41,0x3E}, // O
  {0x7F,0x09,0x09,0x09,0x06}, // P
  {0x3E,0x41,0x51,0x21,0x5E}, // Q
  {0x7F,0x09,0x19,0x29,0x46}, // R
  {0x46,0x49,0x49,0x49,0x31}, // S
  {0x01,0x01,0x7F,0x01,0x01}, // T
  {0x3F,0x40,0x40,0x40,0x3F}, // U
  {0x1F,0x20,0x40,0x20,0x1F}, // V
  {0x7F,0x20,0x18,0x20,0x7F}, // W
  {0x63,0x14,0x08,0x14,0x63}, // X
  {0x03,0x04,0x78,0x04,0x03}, // Y
  {0x61,0x51,0x49,0x45,0x43}, // Z
  {0x00,0x00,0x7F,0x41,0x41}, // [
  {0x02,0x04,0x08,0x10,0x20}, // backslash
  {0x41,0x41,0x7F,0x00,0x00}, // ]
  {0x04,0x02,0x01,0x02,0x04}, // ^
  {0x40,0x40,0x40,0x40,0x40}, // _
  {0x00,0x01,0x02,0x04,0x00}, // `
  {0x20,0x54,0x54,0x54,0x78}, // a
  {0x7F,0x48,0x44,0x44,0x38}, // b
  {0x38,0x44,0x44,0x44,0x20}, // c
  {0x38,0x44,0x44,0x48,0x7F}, // d
  {0x38,0x54,0x54,0x54,0x18}, // e
  {0x08,0x7E,0x09,0x01,0x02}, // f
  {0x08,0x14,0x54,0x54,0x3C}, // g
  {0x7F,0x08,0x04,0x04,0x78}, // h
  {0x00,0x44,0x7D,0x40,0x00}, // i
  {0x20,0x40,0x44,0x3D,0x00}, // j
  {0x00,0x7F,0x10,0x28,0x44}, // k
  {0x00,0x41,0x7F,0x40,0x00}, // l
  {0x7C,0x04,0x18,0x04,0x78}, // m
  {0x7C,0x08,0x04,0x04,0x78}, // n
  {0x38,0x44,0x44,0x44,0x38}, // o
  {0x7C,0x14,0x14,0x14,0x08}, // p
  {0x08,0x14,0x14,0x18,0x7C}, // q
  {0x7C,0x08,0x04,0x04,0x08}, // r
  {0x48,0x54,0x54,0x54,0x20}, // s
  {0x04,0x3F,0x44,0x40,0x20}, // t
  {0x3C,0x40,0x40,0x20,0x7C}, // u
  {0x1C,0x20,0x40,0x20,0x1C}, // v
  {0x3C,0x40,0x30,0x40,0x3C}, // w
  {0x44,0x28,0x10,0x28,0x44}, // x
  {0x0C,0x50,0x50,0x50,0x3C}, // y
  {0x44,0x64,0x54,0x4C,0x44}, // z
  {0x00,0x08,0x36,0x41,0x00}, // {
  {0x00,0x00,0x7F,0x00,0x00}, // |
  {0x00,0x41,0x36,0x08,0x00}, // }
  {0x08,0x08,0x2A,0x1C,0x08}, // ~
};

// ---------------- SSD1306 底层驱动 ----------------
static void oledCmd(uint8_t c) {
  digitalWrite(PIN_OLED_DC, LOW);
  digitalWrite(PIN_OLED_CS, LOW);
  SPI.transfer(c);
  digitalWrite(PIN_OLED_CS, HIGH);
}

static void oledData(const uint8_t *buf, size_t len) {
  digitalWrite(PIN_OLED_DC, HIGH);
  digitalWrite(PIN_OLED_CS, LOW);
  SPI.transferBytes(buf, nullptr, len);
  digitalWrite(PIN_OLED_CS, HIGH);
}

static void oledFlush() {
  oledCmd(0x21); oledCmd(0); oledCmd(SCR_W - 1);  // 列范围
  oledCmd(0x22); oledCmd(0); oledCmd(7);          // 页范围
  oledData(frameBuf, BUF_SIZE);
}

static void oledInit() {
  pinMode(PIN_OLED_CS, OUTPUT);
  pinMode(PIN_OLED_DC, OUTPUT);
  pinMode(PIN_OLED_RST, OUTPUT);

  digitalWrite(PIN_OLED_RST, HIGH);
  delay(10);
  digitalWrite(PIN_OLED_RST, LOW);
  delay(10);
  digitalWrite(PIN_OLED_RST, HIGH);
  delay(50);

  SPI.begin(PIN_OLED_SCK, -1, PIN_OLED_MOSI, PIN_OLED_CS);
  SPI.beginTransaction(SPISettings(8000000, MSBFIRST, SPI_MODE0));

  oledCmd(0xAE);       // 关显示
  oledCmd(0xD5); oledCmd(0x80);
  oledCmd(0xA8); oledCmd(0x3F);
  oledCmd(0xD3); oledCmd(0x00);
  oledCmd(0x40); oledCmd(0x00);
  oledCmd(0x8D); oledCmd(0x14);  // 内部升压
  oledCmd(0x20); oledCmd(0x00);  // 水平寻址
  oledCmd(0xA1);                 // 段重映射
  oledCmd(0xC8);                 // COM 扫描反向
  oledCmd(0xDA); oledCmd(0x12);
  oledCmd(0x81); oledCmd(0xCF);
  oledCmd(0xD9); oledCmd(0xF1);
  oledCmd(0xDB); oledCmd(0x40);
  oledCmd(0xA4);
  oledCmd(0xA6);
  oledCmd(0xAF);       // 开显示
}

// ---------------- 绘图 ----------------
static void fbClear() { memset(frameBuf, 0x00, BUF_SIZE); }

static void fbPixel(int16_t x, int16_t y, uint8_t color) {
  if (x < 0 || x >= SCR_W || y < 0 || y >= SCR_H) return;
  uint32_t idx = (uint32_t)x + (uint32_t)(y >> 3) * SCR_W;
  if (color) frameBuf[idx] |= (1 << (y & 7));
  else       frameBuf[idx] &= ~(1 << (y & 7));
}

static void fbFillRect(int16_t x, int16_t y, int16_t w, int16_t h, uint8_t color) {
  for (int16_t j = y; j < y + h; j++)
    for (int16_t i = x; i < x + w; i++)
      fbPixel(i, j, color);
}

static void fbDrawChar(int16_t &x, int16_t y, char c, uint8_t color) {
  if (c < 32 || c > 126) c = '?';
  const uint8_t *glyph = FONT5X7[c - 32];
  for (uint8_t col = 0; col < 5; col++) {
    uint8_t bits = glyph[col];
    for (uint8_t row = 0; row < 7; row++)
      fbPixel(x + col, y + row, ((bits >> row) & 1) ? color : 0);
  }
  x += 6;
}

static void fbDrawStr(int16_t x, int16_t y, const char *s, uint8_t color) {
  while (*s) { fbDrawChar(x, y, *s++, color); }
}

// ---------------- 摇杆采样 ----------------
static uint16_t readStick(uint8_t pin) {
  uint32_t sum = 0;
  for (uint8_t i = 0; i < AVG_N; i++) sum += analogRead(pin);
  return sum / AVG_N;
}

// 数值转字符串（右对齐4位）
static void fmt4(char *dst, uint16_t v) {
  dst[0] = '0' + (v / 1000) % 10;
  dst[1] = '0' + (v / 100) % 10;
  dst[2] = '0' + (v / 10) % 10;
  dst[3] = '0' + v % 10;
  dst[4] = '\0';
}

// ---------------- 轴抽象：4轴 = LX/LY/RX/RY，含方向反转与开机中值校准 ----------------
const uint8_t AXIS_PIN[4]    = {PIN_STICK_LX, PIN_STICK_LY, PIN_STICK_RX, PIN_STICK_RY};
const char    *AXIS_NAME[4]  = {"LX", "LY", "RX", "RY"};
const bool     AXIS_INVERT[4] = {false, false, true, false};  // 偏航方向反转（推右=增大）
static int16_t axisCenter[4];   // 开机校准得到的中值（反转后的原始ADC值）

// 读某轴原始值（已做方向反转，未校准）
static uint16_t readAxisRaw(uint8_t i) {
  uint16_t v = readStick(AXIS_PIN[i]);
  if (AXIS_INVERT[i]) v = ADC_MAX - v;
  return v;
}

// 读某轴校准值：以 2048 为中心对称输出（限幅 0~4095）
static uint16_t readAxisCal(uint8_t i) {
  int32_t v = 2048 + (int32_t)readAxisRaw(i) - axisCenter[i];
  if (v < 0) v = 0;
  if (v > ADC_MAX) v = ADC_MAX;
  return (uint16_t)v;
}

// 开机中值校准：要求摇杆全部回中，每轴采64次取平均
static void calibrateSticks() {
  fbClear();
  fbDrawStr(2, 1, "CALIBRATING", 1);
  fbDrawStr(2, 12, "DO NOT TOUCH", 1);
  fbDrawStr(2, 24, "KEEP STICKS", 1);
  fbDrawStr(2, 34, "CENTERED !", 1);
  oledFlush();
  Serial.println("[CAL] 开始摇杆中值校准，请保持摇杆回中不要碰...");
  for (uint8_t i = 0; i < 4; i++) {
    uint32_t sum = 0;
    for (uint8_t n = 0; n < 64; n++) { sum += readAxisRaw(i); delay(4); }
    axisCenter[i] = (int16_t)(sum / 64);
    Serial.printf("[CAL] %s center = %d\n", AXIS_NAME[i], axisCenter[i]);
  }
  Serial.println("[CAL] 校准完成");
}

// 画一行轴数据：标签(2字符) + 4位数值 + 条形图（x=40起，最长60像素，中央有中值刻度）
static void drawAxisRow(int16_t y, const char *label, uint16_t val) {
  fbDrawStr(2, y, label, 1);
  char v[5]; fmt4(v, val);
  fbDrawStr(16, y, v, 1);
  fbFillRect(40, y, (val * 60 + ADC_MAX / 2) / ADC_MAX, 7, 1);
  fbFillRect(70, y - 1, 1, 9, 1);   // 中值 2048 刻度线，校准后回中应正好对齐
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println();
  Serial.println("=== 护花使者遥控器 双摇杆测试 ===");

  analogReadResolution(12);           // 0~4095
  analogSetAttenuation(ADC_11db);     // 全量程 0~3.3V

  for (uint8_t i = 0; i < 9; i++) {
    pinMode(BTN_PIN[i], INPUT_PULLUP);   // 按键对地，内部上拉，按下LOW
    btnState[i] = false;
    btnLastChange[i] = 0;
  }

  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);

  pinMode(PIN_OLED_CS, OUTPUT);
  pinMode(PIN_OLED_DC, OUTPUT);
  pinMode(PIN_OLED_RST, OUTPUT);
  oledInit();
  Serial.println("[INIT] OLED 初始化完成");

  // 开机自检：全屏点亮 1 秒（上黄下蓝）
  memset(frameBuf, 0xFF, BUF_SIZE);
  oledFlush();
  Serial.println("[SELFTEST] 全屏点亮 1 秒：上半黄、下半蓝为正常");
  delay(1000);

  // 摇杆中值校准（摇杆回中自动完成）
  calibrateSticks();

  // 蜂鸣器自检：响两短声
  Serial.println("[BUZZER] 自检：两短声");
  beep(80); delay(160); beep(80); delay(160);
}

void loop() {
  // 按键消抖采样（30ms 内忽略抖动），状态变化即记录边沿事件
  uint32_t now = millis();
  for (uint8_t i = 0; i < 9; i++) {
    bool pressed = (digitalRead(BTN_PIN[i]) == LOW);
    if (pressed != btnState[i] && now - btnLastChange[i] >= 30) {
      btnState[i] = pressed;
      btnLastChange[i] = now;
      Serial.printf("[BTN] %s %s\n", BTN_NAME[i], pressed ? "按下" : "释放");
      if (pressed) beep(30);   // 按键按下短鸣提示
    }
  }

  beepUpdate();

  uint16_t lx = readAxisCal(0);
  uint16_t ly = readAxisCal(1);
  uint16_t rx = readAxisCal(2);
  uint16_t ry = readAxisCal(3);

  fbClear();

  // 正常界面：黄区标题 + 蓝区四轴数据 + 按键格
  // 黄色区标题栏（0~15行）
  fbDrawStr(2, 1, "STICK+BTN TEST", 1);
  fbDrawStr(2, 10, "L:ROLL/PITCH R:YAW/THR", 1);

  // 蓝色区：4 行轴数据 + 条形图（校准后的值，回中 = 2048）
  drawAxisRow(18, AXIS_NAME[0], lx);
  drawAxisRow(27, AXIS_NAME[1], ly);
  drawAxisRow(36, AXIS_NAME[2], rx);
  drawAxisRow(45, AXIS_NAME[3], ry);

  // 底部一排 9 个按键指示格（B1~B9），按下反色高亮
  for (uint8_t i = 0; i < 9; i++) {
    int16_t bx = 2 + i * 14;
    int16_t tx = bx + 4;
    if (btnState[i]) {
      fbFillRect(bx, 55, 13, 8, 1);
      fbDrawChar(tx, 55, '1' + i, 0);   // 高亮格内反色数字
    } else {
      fbDrawChar(tx, 55, '1' + i, 1);
    }
  }

  oledFlush();

  // 串口同步输出，便于日志验证
  static uint32_t lastLog = 0;
  if (millis() - lastLog >= 250) {
    lastLog = millis();
    Serial.printf("LX=%4d LY=%4d RX=%4d RY=%4d | BTN:", lx, ly, rx, ry);
    for (uint8_t i = 0; i < 9; i++) Serial.printf("%d", btnState[i] ? 1 : 0);
    Serial.println();
  }

  delay(50);  // 约 20Hz 刷新
}
