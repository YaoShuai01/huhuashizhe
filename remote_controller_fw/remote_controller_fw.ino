/*
 * 护花使者 遥控器固件 - 双摇杆 + 9按键 + OLED 遥控/测试
 * 硬件：ESP32-S3 DevKitC-1 + 0.96寸 SSD1306 128x64 SPI 黄蓝双色 OLED + 左右摇杆 + 9个微动按钮
 * OLED接线：SCK=GPIO12, MOSI=GPIO11, RES=GPIO14, DC=GPIO13, CS=GPIO10, VCC=3V3
 * 左摇杆接线：X(横滚)=GPIO1, Y(俯仰)=GPIO2, 电位器两端=3V3/GND
 * 右摇杆接线：X(偏航)=GPIO4, Y(油门)=GPIO5, 电位器两端=3V3/GND
 * 按键接线（对地，按下LOW，内部上拉）：
 *   俯仰+=GPIO15, 俯仰-=GPIO16, 横滚+=GPIO17, 横滚-=GPIO18, 偏航+=GPIO21,
 *   偏航-=GPIO38, 喷洒+=GPIO39, 喷洒-=GPIO40, 喷洒启停=GPIO41
 * 蜂鸣器接线：无源蜂鸣器 + 极=GPIO42（2700Hz 方波驱动，未接100Ω限流电阻），- 极=GND
 *
 * PC 手柄模式（有线 USB HID）：
 *   上电时同时按住「偏航微调+」和「偏航微调-」保持 4 秒进入。
 *   进入后不启动 WiFi/ESP-NOW，不连飞控；必须插板上原生 USB 口（不是 CH343 那个）。
 *   左摇杆=左摇杆(X/Y)，右摇杆=右摇杆(Z/Rz)，9 个按键 = 按钮 1..9（按上面顺序）。
 *
 * 遥控模式（默认）：
 *   不加入飞控 AP（AP 让给手机 APP）。只扫描 "HuHuaShiZhe-Drone" 拿到 BSSID/信道，
 *   然后用 ESP-NOW 点对点直连飞控：50Hz 发控制帧，飞控 10Hz 回遥测
 *   协议 ARM/PIT/ROL/THR/YAW/SPR；THR 为增量油门，飞控未解锁时强制为 0
 *   遥测帧 TLM:解锁,高度cm,升降cm/s,卫星,横滚0.1°,俯仰,航向,速度dm/s,定位
 * 按键：
 *   B1~B6 俯仰/横滚/偏航微调，B7/B8 喷洒加减档，B9 短按喷洒启停
 *   B9 长按 1.5 秒切换遥控页/测试页；测试页 B7+B8+B4 打开游戏菜单
 * 说明：黄蓝双色屏硬件分区——第0~15行（页0~1）点亮为黄色，第16~63行（页2~7）点亮为蓝色
 * 自包含 SSD1306 驱动，不依赖第三方库
 */

#include <Arduino.h>
#include <SPI.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include "USB.h"
#include "USBHIDGamepad.h"
#include "cnfont.h"   // 16x16 汉字点阵（gen_cnfont.ps1 生成）

#define FW_VERSION "RC v3"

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
const char    *BTN_NAME[9] = {"俯仰+", "俯仰-", "横滚+", "横滚-",
                              "偏航+", "偏航-", "喷洒+", "喷洒-", "喷洒启停"};
static bool btnState[9];        // 当前是否按下（15ms 稳定消抖后）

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

// 阻塞等待：期间正常关闭到期的蜂鸣（校准流程内部用，主循环用 beepUpdate）
// 修复：以前校准开始那声 beep(300) 会因为主循环阻塞关不掉而响满全程
static void waitMs(uint32_t ms) {
  const uint32_t end = millis() + ms;
  while (millis() < end) {
    beepUpdate();
    delay(15);
  }
}

// ================= 贪吃蛇游戏（B9 进入/退出） =================
// 棋盘：蓝区 16~63 行 = 32列 x 12行，每格4像素；黄区显示得分
// 操作：左摇杆 或 B1前/B2后/B4左/B3右；死亡或开局任意方向输入继续
#define GRID_W   32
#define GRID_H   12
#define CELL     4
#define FIELD_Y  16
#define SNAKE_CAP (GRID_W * GRID_H)

static int8_t  snakeX[SNAKE_CAP], snakeY[SNAKE_CAP];
static int16_t snakeHead, snakeLen;
static bool    cellOcc[SNAKE_CAP];      // 占用表：碰撞检测与食物生成
static int16_t foodIdx;
static int8_t  dirX, dirY;              // 当前实际移动方向（格/帧）
static int8_t  pendX, pendY;            // 待应用方向（防止一帧内180度掉头）
static uint32_t snakeLastTick;
static uint16_t tickMs;
static uint16_t score, bestScore = 0;
static uint8_t  snakePhase;             // 0=等待开始 1=进行中 2=结束
static uint8_t  snakeDeathCause;        // 0=撞墙 1=撞到自己 2=通关
static bool     foodBlink = false;
static uint32_t blinkLast;

// 蛇身第 i 节（0=头）在环形缓冲中的下标
static int16_t snakeAt(int16_t i) {
  int16_t idx = snakeHead - i;
  while (idx < 0) idx += SNAKE_CAP;
  return idx % SNAKE_CAP;
}

static void snakeSpawnFood() {
  // 随机找空格，200次失败后线性扫描；全满即通关
  for (uint16_t t = 0; t < 200; t++) {
    int16_t c = random(SNAKE_CAP);
    if (!cellOcc[c]) { foodIdx = c; return; }
  }
  for (int16_t c = 0; c < SNAKE_CAP; c++) {
    if (!cellOcc[c]) { foodIdx = c; return; }
  }
  foodIdx = -1;   // 无空格=通关
}

static void snakeReset() {
  memset(cellOcc, 0, sizeof(cellOcc));
  snakeHead = 0;
  snakeLen = 4;
  for (int16_t i = 0; i < snakeLen; i++) {   // 初始向右，身体在左侧
    snakeX[i] = 8 - i;
    snakeY[i] = GRID_H / 2;
    cellOcc[snakeY[i] * GRID_W + snakeX[i]] = true;
  }
  dirX = 1; dirY = 0;
  pendX = 1; pendY = 0;
  score = 0;
  tickMs = 220;
  snakeLastTick = millis();
  blinkLast = millis();
  snakeSpawnFood();
}

// 读方向输入：0=无 1=前(上) 2=后(下) 3=左 4=右；按键优先，摇杆死区±400
static int8_t snakeReadDir() {
  if (btnState[0]) return 1;
  if (btnState[1]) return 2;
  if (btnState[3]) return 3;
  if (btnState[2]) return 4;
  if (readAxisCal(1) < 1648) return 1;
  if (readAxisCal(1) > 2448) return 2;
  if (readAxisCal(0) < 1648) return 3;
  if (readAxisCal(0) > 2448) return 4;
  return 0;
}

// 应用待定方向：禁止180度掉头
static void snakeApplyDir(int8_t d) {
  int8_t nx = dirX, ny = dirY;
  if (d == 1)      { nx = 0;  ny = -1; }
  else if (d == 2) { nx = 0;  ny = 1;  }
  else if (d == 3) { nx = -1; ny = 0;  }
  else if (d == 4) { nx = 1;  ny = 0;  }
  if (nx == -dirX && ny == -dirY) return;   // 掉头非法
  pendX = nx; pendY = ny;
}

static void snakeGameOver(uint8_t cause) {
  snakeDeathCause = cause;
  snakePhase = 2;
  if (score > bestScore) bestScore = score;
  const char *causeName = (cause == 0) ? "撞墙" : (cause == 1) ? "撞到自己" : "通关";
  Serial.printf("[SNAKE] 游戏结束(%s) 得分=%d 最高=%d\n", causeName, score, bestScore);
  beep(500);   // 死亡长鸣
}

static void snakeTick() {
  dirX = pendX; dirY = pendY;
  int16_t hx = snakeX[snakeHead] + dirX;
  int16_t hy = snakeY[snakeHead] + dirY;

  // 撞墙
  if (hx < 0 || hx >= GRID_W || hy < 0 || hy >= GRID_H) { snakeGameOver(0); return; }

  bool eating = (hy * GRID_W + hx == foodIdx);
  if (!eating) {
    // 尾巴先移走再判碰撞（尾巴当前格可以让给新头）
    int16_t tail = snakeAt(snakeLen - 1);
    cellOcc[snakeY[tail] * GRID_W + snakeX[tail]] = false;
  }
  int16_t hIdx = hy * GRID_W + hx;
  if (cellOcc[hIdx]) { snakeGameOver(1); return; }   // 撞自己

  snakeHead = (snakeHead + 1) % SNAKE_CAP;
  snakeX[snakeHead] = hx;
  snakeY[snakeHead] = hy;
  cellOcc[hIdx] = true;

  if (eating) {
    snakeLen++;
    score++;
    if (tickMs > 110) tickMs -= 4;   // 越吃越快
    Serial.printf("[SNAKE] 吃到食物 得分=%d 长度=%d\n", score, snakeLen);
    beep(40);
    snakeSpawnFood();
    if (foodIdx < 0) { Serial.println("[SNAKE] 通关！棋盘已占满"); snakeGameOver(2); }
  }
}

// 画单个棋盘格（蓝区）
static void snakeDrawCell(int16_t gx, int16_t gy) {
  fbFillRect(gx * CELL, FIELD_Y + gy * CELL, CELL, CELL, 1);
}

static void snakeDraw() {
  fbClear();
  // 黄区 HUD
  char buf[32];
  drawMixed(2, 2, "贪吃蛇", 1);
  snprintf(buf, sizeof(buf), "得分:%u", score);
  drawMixed(46, 2, buf, 1);
  fbFillRect(0, 15, 128, 1, 1);   // 棋盘顶边线（黄蓝分界线）

  if (snakePhase == 0) {
    if ((millis() / 400) & 1) drawMixed(49, 40, "开始!", 1);   // 闪烁提示
  } else {
    // 蛇身
    for (int16_t i = 0; i < snakeLen; i++) {
      int16_t idx = snakeAt(i);
      snakeDrawCell(snakeX[idx], snakeY[idx]);
    }
    // 食物：闪烁（亮时实心，灭时空心边框）
    if (foodIdx >= 0) {
      int16_t fx = foodIdx % GRID_W, fy = foodIdx / GRID_W;
      int16_t px = fx * CELL, py = FIELD_Y + fy * CELL;
      if (foodBlink) fbFillRect(px, py, CELL, CELL, 1);
      else {
        fbFillRect(px, py, CELL, 1, 1);
        fbFillRect(px, py + CELL - 1, CELL, 1, 1);
        fbFillRect(px, py, 1, CELL, 1);
        fbFillRect(px + CELL - 1, py, 1, CELL, 1);
      }
    }
    if (snakePhase == 2) {
      fbFillRect(8, 22, 112, 34, 0);   // 深色底板
      if (snakeDeathCause == 2)      drawMixed(37, 24, "胜利通关!", 1);
      else if (snakeDeathCause == 0) drawMixed(52, 24, "撞墙", 1);
      else                           drawMixed(40, 24, "撞到自己", 1);
      snprintf(buf, sizeof(buf), "得分:%u 最高:%u", score, bestScore);
      drawMixed(19, 36, buf, 1);
      drawMixed(43, 48, "B1=再来", 1);
    }
  }
  oledFlush();
}

static void snakeFrame() {
  int8_t d = snakeReadDir();
  if (snakePhase == 0) {
    if (d != 0) {
      snakePhase = 1;
      snakeReset();
      Serial.println("[SNAKE] 游戏开始");
      beep(60);   // 开局提示音
    }
  } else if (snakePhase == 1) {
    if (d != 0) snakeApplyDir(d);
    uint32_t now = millis();
    if (now - snakeLastTick >= tickMs) {
      snakeLastTick = now;
      snakeTick();
    }
    if (now - blinkLast >= 200) { blinkLast = now; foodBlink = !foodBlink; }
  } else {   // 结束：任意方向输入重新开始
    if (d != 0) { snakePhase = 1; snakeReset(); Serial.println("[SNAKE] 再来一局"); beep(60); }
  }
  snakeDraw();
}

// ================= 超级马里奥（横版跑酷：B1跳 B3右 B4左，终点旗通关） =================
#define MW_COLS 64              // 关卡宽（格）
#define MW_ROWS 6               // 关卡高（格），场区在蓝区 48px
#define MTS 8                   // 格子像素
#define MFY 16                  // 场区起始y
#define MLEVEL_PX (MW_COLS * MTS)  // 关卡总像素宽
#define ENEMY_MAX 4

static uint8_t marioMap[MW_ROWS][MW_COLS];   // 0=空 1=实心
static int16_t coinCX[16], coinCY[16];       // 金币（格坐标）
static bool    coinGot[16];
static uint8_t coinN;
static float   enemyX[ENEMY_MAX];
static int8_t  enemyRow[ENEMY_MAX];          // 脚下实心砖所在行
static int8_t  enemyDir[ENEMY_MAX];
static int8_t  enemyMinC[ENEMY_MAX], enemyMaxC[ENEMY_MAX];
static bool    enemyAlive[ENEMY_MAX];
static uint8_t enemyN;
static float   plX, plY, plVx, plVy;
static bool    onGround, walkAnim;
static uint8_t mLives;
static uint16_t marioScore, marioBest = 0;
static uint8_t  marioPhase;                  // 1=进行中 2=结束 3=通关
static int16_t  camX;
static bool     coinBlink;
static uint32_t coinBlinkLast;

static bool tileSolid(int16_t r, int16_t c) {
  if (c < 0 || c >= MW_COLS) return true;    // 左右边界墙
  if (r < 0 || r >= MW_ROWS) return false;
  return marioMap[r][c] != 0;
}

static void marioBuildLevel() {
  memset(marioMap, 0, sizeof(marioMap));
  for (int16_t c = 0; c < MW_COLS; c++) marioMap[5][c] = 1;    // 地面
  const int8_t gaps[] = {12, 13, 14, 30, 31, 32, 46, 47, 48};  // 裂坑
  for (uint8_t i = 0; i < sizeof(gaps); i++) marioMap[5][gaps[i]] = 0;
  // 平台（第3行）
  const int8_t pf[] = {8, 9, 10, 11, 20, 21, 22, 23, 24, 36, 37, 38, 39, 52, 53, 54, 55};
  for (uint8_t i = 0; i < sizeof(pf); i++) marioMap[3][pf[i]] = 1;
  // 高处单块（第1行）
  const int8_t blk[] = {16, 28, 44};
  for (uint8_t i = 0; i < sizeof(blk); i++) marioMap[1][blk[i]] = 1;
  // 金币
  coinN = 0;
  const int8_t cRow2[] = {9, 21, 22, 23, 37, 53};             // 平台上方
  const int8_t cRow4[] = {5, 18, 26, 34, 42};                 // 地面上方
  for (uint8_t i = 0; i < sizeof(cRow2); i++) { coinCX[coinN] = cRow2[i]; coinCY[coinN] = 2; coinGot[coinN] = false; coinN++; }
  for (uint8_t i = 0; i < sizeof(cRow4); i++) { coinCX[coinN] = cRow4[i]; coinCY[coinN] = 4; coinGot[coinN] = false; coinN++; }
  // 敌人（地面两只 + 平台一只）
  enemyN = 0;
  enemyX[enemyN] = 18 * 8; enemyRow[enemyN] = 5; enemyDir[enemyN] = -1; enemyMinC[enemyN] = 15; enemyMaxC[enemyN] = 29; enemyAlive[enemyN] = true; enemyN++;
  enemyX[enemyN] = 40 * 8; enemyRow[enemyN] = 5; enemyDir[enemyN] = -1; enemyMinC[enemyN] = 33; enemyMaxC[enemyN] = 45; enemyAlive[enemyN] = true; enemyN++;
  enemyX[enemyN] = 21 * 8 + 1; enemyRow[enemyN] = 3; enemyDir[enemyN] = 1; enemyMinC[enemyN] = 20; enemyMaxC[enemyN] = 24; enemyAlive[enemyN] = true; enemyN++;
}

static void marioRespawn() {
  plX = 16; plY = 48; plVx = 0; plVy = 0;
  onGround = true; camX = 0;
}

static void marioStart() {
  marioBuildLevel();
  mLives = 3; marioScore = 0; marioPhase = 1;
  marioRespawn();
  coinBlink = true; coinBlinkLast = millis();
  Serial.println("[MARIO] 游戏开始");
  beep(80);
}

static void marioDie() {
  mLives--;
  beep(400);
  Serial.printf("[MARIO] 死亡 剩余生命=%d 得分=%d\n", mLives, marioScore);
  if (mLives == 0) {
    marioPhase = 2;
    if (marioScore > marioBest) marioBest = marioScore;
    Serial.printf("[MARIO] 游戏结束 得分=%d 最高=%d\n", marioScore, marioBest);
  } else {
    marioRespawn();
  }
}

static void marioInput() {
  if (btnState[2] || readAxisCal(0) > 2448) { plVx = 1.3f; }
  else if (btnState[3] || readAxisCal(0) < 1648) { plVx = -1.3f; }
  else plVx = 0;
  if (btnState[0] || readAxisCal(1) < 1648) {
    if (onGround) { plVy = -2.9f; beep(25); }   // 跳跃
  }
}

static void marioPhysics() {
  // 水平移动 + 碰撞
  plX += plVx;
  if (plX < 0) plX = 0;
  if (plX > MLEVEL_PX - 6) plX = MLEVEL_PX - 6;
  {
    int16_t r0 = ((int)plY - MFY) / 8, r1 = ((int)(plY + 7) - MFY) / 8;
    if (plVx > 0) {
      int16_t c = ((int)(plX + 5)) / 8;
      for (int16_t r = r0; r <= r1; r++)
        if (tileSolid(r, c)) { plX = c * 8 - 6; break; }
    } else if (plVx < 0) {
      int16_t c = ((int)plX) / 8;
      for (int16_t r = r0; r <= r1; r++)
        if (tileSolid(r, c)) { plX = (c + 1) * 8; break; }
    }
  }
  // 垂直移动 + 碰撞
  plVy += 0.16f;
  if (plVy > 3) plVy = 3;
  plY += plVy;
  onGround = false;
  {
    int16_t c0 = ((int)plX) / 8, c1 = ((int)(plX + 5)) / 8;
    if (plVy > 0) {
      int16_t r = ((int)(plY + 7) - MFY) / 8;
      for (int16_t c = c0; c <= c1; c++)
        if (tileSolid(r, c)) { plY = MFY + r * 8 - 8; plVy = 0; onGround = true; break; }
    } else if (plVy < 0) {
      int16_t r = ((int)plY - MFY) / 8;
      for (int16_t c = c0; c <= c1; c++)
        if (tileSolid(r, c)) { plY = MFY + (r + 1) * 8; plVy = 0; break; }
    }
  }
}

static void marioFrame() {
  if (marioPhase == 1) {
    marioInput();
    marioPhysics();

    // 坠坑
    if (plY > 56) marioDie();

    // 金币收集
    for (uint8_t i = 0; i < coinN; i++) {
      if (coinGot[i]) continue;
      int16_t cx = coinCX[i] * 8 + 2, cy = MFY + coinCY[i] * 8 + 2;
      if ((int)plX < cx + 4 && (int)plX + 6 > cx && (int)plY < cy + 4 && (int)plY + 8 > cy) {
        coinGot[i] = true;
        marioScore++;
        Serial.printf("[MARIO] 金币 得分=%d\n", marioScore);
        beep(50);
      }
    }

    // 敌人巡逻 + 碰撞
    for (uint8_t i = 0; i < enemyN; i++) {
      if (!enemyAlive[i]) continue;
      enemyX[i] += enemyDir[i] * 0.4f;
      int16_t aheadC = enemyDir[i] > 0 ? (int)((enemyX[i] + 5.9f) / 8) : (int)(enemyX[i] / 8);
      if (!tileSolid(enemyRow[i], aheadC)) enemyDir[i] = -enemyDir[i];   // 前方悬空/撞墙调头
      int16_t col = (int)(enemyX[i] / 8);
      if (col < enemyMinC[i] || col > enemyMaxC[i]) enemyDir[i] = -enemyDir[i];
      float ey = MFY + enemyRow[i] * 8 - 6;
      bool overlap = (int)plX < enemyX[i] + 6 && (int)plX + 6 > enemyX[i] &&
                     (int)plY < ey + 6 && (int)plY + 8 > ey;
      if (overlap) {
        if (plVy > 0.3f && (int)(plY + 8) - ey < 5) {   // 踩踏
          enemyAlive[i] = false;
          plVy = -2.0f;
          marioScore += 5;
          Serial.println("[MARIO] 踩到敌人 +5");
          beep(60);
        } else {
          marioDie();
          break;
        }
      }
    }

    // 到达终点旗
    if (marioPhase == 1 && plX >= 61 * 8) {
      marioPhase = 3;
      if (marioScore > marioBest) marioBest = marioScore;
      Serial.printf("[MARIO] 通关！得分=%d 最高=%d\n", marioScore, marioBest);
      beep(100); delay(150); beep(100); delay(150); beep(300);
    }

    // 摄像机跟随
    int16_t want = (int)plX - 60;
    if (want < 0) want = 0;
    if (want > MLEVEL_PX - 128) want = MLEVEL_PX - 128;
    camX = want;
  }

  uint32_t now = millis();
  if (now - coinBlinkLast >= 250) { coinBlinkLast = now; coinBlink = !coinBlink; }
  if (marioPhase == 1) walkAnim = (now / 120) & 1;

  // 绘制
  fbClear();
  char buf[32];
  snprintf(buf, sizeof(buf), "得分:%u 生命:%u", marioScore, mLives);
  drawMixed(2, 2, buf, 1);
  fbFillRect(0, 15, 128, 1, 1);

  int16_t c0 = camX / 8;
  for (int16_t c = c0; c <= c0 + 16 && c < MW_COLS; c++) {
    for (int8_t r = 0; r < MW_ROWS; r++) {
      if (marioMap[r][c]) {
        int16_t px = c * 8 - camX, py = MFY + r * 8;
        fbFillRect(px, py, 8, 8, 1);
        fbPixel(px + 4, py + 4, 0);          // 砖心留点做质感
      }
    }
  }
  if (coinBlink) {
    for (uint8_t i = 0; i < coinN; i++) {
      if (coinGot[i]) continue;
      int16_t px = coinCX[i] * 8 + 2 - camX, py = MFY + coinCY[i] * 8 + 2;
      fbFillRect(px + 1, py, 2, 1, 1);       // 菱形金币
      fbFillRect(px, py + 1, 4, 2, 1);
      fbFillRect(px + 1, py + 3, 2, 1, 1);
    }
  }
  for (uint8_t i = 0; i < enemyN; i++) {
    if (!enemyAlive[i]) continue;
    int16_t px = (int)enemyX[i] - camX, py = MFY + enemyRow[i] * 8 - 6;
    fbFillRect(px, py, 6, 6, 1);
    fbPixel(px + 1, py + 1, 0); fbPixel(px + 4, py + 1, 0);   // 眼睛
  }
  {   // 终点旗（第61列）
    int16_t fx = 61 * 8 - camX;
    if (fx > -8 && fx < 128) {
      fbFillRect(fx + 3, MFY + 8, 1, 40, 1);
      fbFillRect(fx + 4, MFY + 8, 5, 4, 1);
    }
  }
  {   // 玩家（6x8）
    int16_t ppx = (int)plX - camX, ppy = (int)plY;
    fbFillRect(ppx, ppy, 6, 8, 1);         // 身体
    fbFillRect(ppx + 1, ppy + 2, 3, 2, 0); // 脸
    if (!onGround) fbFillRect(ppx + 3, ppy + 4, 2, 2, 0);
    else if (walkAnim) fbPixel(ppx + (plVx >= 0 ? 1 : 4), ppy + 7, 0);   // 走路迈腿
  }

  if (marioPhase == 2) {
    fbFillRect(8, 22, 112, 34, 0);
    drawMixed(40, 24, "游戏结束", 1);
    snprintf(buf, sizeof(buf), "得分:%u 最高:%u", marioScore, marioBest);
    drawMixed(19, 36, buf, 1);
    drawMixed(43, 48, "B1=再来", 1);
  } else if (marioPhase == 3) {
    fbFillRect(8, 22, 112, 34, 0);
    drawMixed(37, 24, "通关胜利!", 1);
    snprintf(buf, sizeof(buf), "得分:%u 最高:%u", marioScore, marioBest);
    drawMixed(19, 36, buf, 1);
    drawMixed(43, 48, "B1=再来", 1);
  }
  oledFlush();
}

// ================= 游戏菜单（B9 逐级退出：游戏→菜单→测试页；上下键选，左右键进） =================
#define UI_TEST 0
#define UI_MENU 1
#define UI_GAME 2
#define UI_RC   3
static uint8_t uiMode = UI_RC;
static int8_t  gameSel = 0;              // 0=贪吃蛇 1=超级马里奥

static void drawMenu() {
  static bool prevU = false, prevD = false, prevCombo = false;
  bool u = btnState[0] || readAxisCal(1) < 1648;
  bool d = btnState[1] || readAxisCal(1) > 2448;
  if (u && !prevU) gameSel = 0;
  if (d && !prevD) gameSel = 1;
  prevU = u; prevD = d;
  // 进入游戏组合键：喷洒+(B7) + 喷洒-(B8) + 左方向键(B4) 三键同按，防误触
  bool combo = btnState[6] && btnState[7] && btnState[3];
  if (combo && !prevCombo) {
    uiMode = UI_GAME;
    if (gameSel == 0) snakePhase = 0;
    else marioStart();
    prevCombo = combo;
    return;
  }
  prevCombo = combo;

  fbClear();
  // 黄区：当前选中的游戏名（发挥双色屏优势，选中项上黄区）
  if (gameSel == 0) drawMixed(46, 2, "贪吃蛇", 1);
  else              drawMixed(34, 2, "超级马里奥", 1);
  fbFillRect(0, 15, 128, 1, 1);
  // 蓝区：选项列表，选中行反色块
  if (gameSel == 0) {
    fbFillRect(15, 22, 46, 16, 1);
    drawMixed(20, 24, "贪吃蛇", 0);
    drawMixed(20, 44, "超级马里奥", 1);
  } else {
    drawMixed(20, 24, "贪吃蛇", 1);
    fbFillRect(15, 42, 70, 16, 1);
    drawMixed(20, 44, "超级马里奥", 0);
  }
  oledFlush();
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

// ---------------- 中英混排绘制：汉字12x12（宋体点阵，连笔画），ASCII 5x7（垂直居中） ----------------
static int16_t cnLookup(uint32_t cp) {
  for (uint16_t i = 0; i < CN_COUNT; i++)
    if (CN_CP[i] == cp) return i;
  return -1;
}

// 画一个汉字（找不到则画空框占位）
static void drawCNChar(int16_t x, int16_t y, uint32_t cp, uint8_t color) {
  int16_t idx = cnLookup(cp);
  if (idx < 0) {
    fbFillRect(x, y, 12, 1, 1);
    fbFillRect(x, y + 11, 12, 1, 1);
    fbFillRect(x, y, 1, 12, 1);
    fbFillRect(x + 11, y, 1, 12, 1);
    return;
  }
  const uint8_t *g = CN_GLYPH[idx];
  for (uint8_t col = 0; col < CN_W; col++) {
    uint8_t b0 = g[col * 2], b1 = g[col * 2 + 1];
    for (uint8_t row = 0; row < 8; row++)
      fbPixel(x + col, y + row, ((b0 >> row) & 1) ? color : 0);
    for (uint8_t row = 0; row < 4; row++)
      fbPixel(x + col, y + 8 + row, ((b1 >> row) & 1) ? color : 0);
  }
}

// 中英混排字符串，返回结束x坐标
static int16_t drawMixed(int16_t x, int16_t y, const char *s, uint8_t color) {
  while (*s) {
    uint8_t c = (uint8_t)*s;
    if (c < 0x80) {
      fbDrawChar(x, y + 2, *s, color);
      x += 6; s++;
    } else {
      uint32_t cp = ((c & 0x0F) << 12) | (((uint8_t)s[1] & 0x3F) << 6) | ((uint8_t)s[2] & 0x3F);
      drawCNChar(x, y, cp, color);
      x += CN_W; s += 3;
    }
  }
  return x;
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

// 开机中值校准：先等摇杆静止再采样。
// 之前固定采 256ms，开机时手还扶着摇杆就会把错误位置记成中点，
// 之后增量油门会一直从中位偏移，表现为「油门自己慢慢往上爬」。
static void calibrateSticks() {
  fbClear();
  fbDrawStr(2, 1, "CALIBRATING", 1);
  fbDrawStr(2, 12, "DO NOT TOUCH", 1);
  fbDrawStr(2, 26, "RELEASE STICKS", 1);
  fbDrawStr(2, 36, "AND WAIT", 1);
  oledFlush();
  Serial.println("[CAL] 开始摇杆中值校准：等摇杆静止后再采样");

  // 等静止：连续 300ms 内每轴波动 < 30 才认为手已经松开
  uint16_t mn[4], mx[4];
  for (uint8_t i = 0; i < 4; i++) { mn[i] = 4095; mx[i] = 0; }
  const uint32_t start = millis();
  uint32_t win = start;
  uint32_t lastFlush = 0;
  bool still = false;
  while (millis() - start < 6000) {
    for (uint8_t i = 0; i < 4; i++) {
      const uint16_t v = readAxisRaw(i);
      if (v < mn[i]) mn[i] = v;
      if (v > mx[i]) mx[i] = v;
    }
    if (millis() - win >= 300) {
      still = true;
      for (uint8_t i = 0; i < 4; i++) if (mx[i] - mn[i] > 30) still = false;
      if (still) break;
      for (uint8_t i = 0; i < 4; i++) { mn[i] = 4095; mx[i] = 0; }
      win = millis();
    }
    if (millis() - lastFlush >= 50) {
      lastFlush = millis();
      const int w = (int)((millis() - start) * 120 / 6000);
      fbFillRect(2, 52, 124, 6, 0);
      fbFillRect(2, 52, w, 6, 1);
      oledFlush();
    }
    beepUpdate();
    delay(5);
  }
  if (!still) Serial.println("[CAL] 摇杆一直没静止，按当前值校准");

  // 静止后再平均 128 次，进一步压噪
  for (uint8_t i = 0; i < 4; i++) {
    uint32_t sum = 0;
    for (uint8_t n = 0; n < 128; n++) { sum += readAxisRaw(i); beepUpdate(); delay(2); }
    axisCenter[i] = (int16_t)(sum / 128);
    Serial.printf("[CAL] %s center = %d\n", AXIS_NAME[i], axisCenter[i]);
  }
  Serial.println("[CAL] 校准完成");
  beep(80);
}

// 画一行轴数据：标签(2字符) + 4位数值 + 条形图（x=40起，最长60像素，中央有中值刻度）
static void drawAxisRow(int16_t y, const char *label, uint16_t val) {
  fbDrawStr(2, y, label, 1);
  char v[5]; fmt4(v, val);
  fbDrawStr(16, y, v, 1);
  fbFillRect(40, y, (val * 60 + ADC_MAX / 2) / ADC_MAX, 7, 1);
  fbFillRect(70, y - 1, 1, 9, 1);   // 中值 2048 刻度线，校准后回中应正好对齐
}

// ================= 遥控链路：ESP-NOW 点对点（不再连 AP） =================
// 飞控 AP 留给手机 APP（图传/设置）。手柄只扫描一次 AP，拿到 BSSID 和信道，
// 然后用 ESP-NOW 直接和飞控对发：控制 50Hz、遥测 10Hz。
// 之前手柄也当 AP 客户端，AP 名额被挤占后手机/手柄互相踢，遥测就时有时无。
#define FC_AP_SSID      "HuHuaShiZhe-Drone"   // 只用来扫描 BSSID/信道，不做连接
#define RC_SEND_MS      10       // 100Hz 控制帧（50Hz 手感延迟明显，翻倍提速）
#define RC_DRAW_MS      100      // 10Hz 屏幕刷新
#define RC_LINK_TIMEOUT 1500     // 1.5s 没遥测才断油门（飞控自己是 2s 断油门）
#define RC_RESCAN_TIMEOUT 8000   // 8 秒都没遥测才重新扫描（扫描会跳信道，不能轻易做）
#define RC_DEADBAND     40       // 摇杆 ADC 死区
#define RC_TRIM_LIMIT   30       // 手柄微调范围
#define RC_THR_DEADBAND 180      // 回中保持死区，中位附近不积分
#define RC_THR_RATE     50.0f    // 油门变化率 %/s（满杆）
#define RC_SIGN_PIT     -1   // 前进/后退反了，已翻转
#define RC_SIGN_ROL     1
#define RC_SIGN_YAW     1
#define RC_SIGN_THR     -1   // 油门方向反了：最低位曾当成大油门，已翻转

// 大疆式 CSC 解锁：两杆同时推到任意角落（内八/外八都行），保持 2 秒
// 只要求四个轴都到极限，不依赖单轴方向；够不到就继续降低 GEST_THRESH
#define GEST_THRESH    900    // 约 44% 行程
#define GEST_HOLD_MS   1000   // CSC 按住 1 秒解锁
#define B9_LONG_MS     2000   // B9 长按 2 秒上锁（未解锁时切测试页）

static uint8_t rcPeerMac[6] = {0};        // 飞控 AP 的 MAC（ESP-NOW 对端）
static uint8_t rcChannel = 6;
static volatile bool rcPeerValid = false;
static volatile bool rcLink = false;
static volatile bool rcArmed = false;
static volatile uint32_t rcStatusOk = 0;   // 最近一帧遥测时间
static volatile int rcRssi = 0;            // ESP-NOW 收包 RSSI
static volatile float rcAlt = 0.0f;
static volatile float rcSpd = 0.0f;
static volatile int rcSats = 0;
static volatile float rcAngRoll = 0.0f, rcAngPitch = 0.0f, rcAngYaw = 0.0f;
static volatile float rcVario = 0.0f;
static volatile int rcFix = 0;

static uint32_t rcLastSend = 0;
static uint32_t rcLastDraw = 0;
static uint32_t rcLastLog = 0;
static volatile uint32_t rcPackets = 0;
static volatile uint32_t rcTxOk = 0;
static volatile uint32_t rcTxFail = 0;
static float rcThrottle = 0.0f;
static int rcTrimPit = 0, rcTrimRoll = 0, rcTrimYaw = 0;
static int rcSprayLevel = 3;
static bool rcSprayOn = false;
static int rcPit = 0, rcRol = 0, rcYaw = 0, rcThr = 0;
static bool rcArmSeq = false;
static uint32_t rcArmSeqStart = 0;
static bool rcArmSeqDisarm = false;
static bool rcArm0Logged = false;
static bool rcArm1Logged = false;
static bool rcGestureActive = false;
static uint8_t rcGestProgress = 0;
static uint8_t rcB9Progress = 0;

// 一键全套校准手势：上锁状态同时按住 B2(俯仰-) + B4(横滚-) 1.5 秒。
// 依次执行：摇杆回中 → 陀螺零偏 → 水平校准 → 高度零点 → 磁力计（旋转360°）
static bool rcCalBusy = false;          // 校准序列进行中（防止重复触发）
static uint32_t rcCalHoldStart = 0;

static int axisToPercent(uint16_t v, int deadband = RC_DEADBAND) {
  const int d = (int)v - 2048;
  if (abs(d) < deadband) return 0;
  return constrain(d * 100 / 2047, -100, 100);
}

static void rcButtonAction(uint8_t i) {
  switch (i) {
    case 0: rcTrimPit = constrain(rcTrimPit + 1, -RC_TRIM_LIMIT, RC_TRIM_LIMIT); break;
    case 1: rcTrimPit = constrain(rcTrimPit - 1, -RC_TRIM_LIMIT, RC_TRIM_LIMIT); break;
    case 2: rcTrimRoll = constrain(rcTrimRoll + 1, -RC_TRIM_LIMIT, RC_TRIM_LIMIT); break;
    case 3: rcTrimRoll = constrain(rcTrimRoll - 1, -RC_TRIM_LIMIT, RC_TRIM_LIMIT); break;
    case 4: rcTrimYaw = constrain(rcTrimYaw + 1, -RC_TRIM_LIMIT, RC_TRIM_LIMIT); break;
    case 5: rcTrimYaw = constrain(rcTrimYaw - 1, -RC_TRIM_LIMIT, RC_TRIM_LIMIT); break;
    case 6: rcSprayLevel = constrain(rcSprayLevel + 1, 1, 6); break;
    case 7: rcSprayLevel = constrain(rcSprayLevel - 1, 1, 6); break;
    default: break;
  }
}

// B9：短按喷洒启停；长按 1.5 秒切换遥控页/测试页
static void b9Tick(uint32_t now) {
  static bool prev = false;
  static uint32_t downAt = 0;
  static bool longFired = false;
  static bool b9Ready = false;
  static bool b9Warned = false;

  const bool down = btnState[8];
  if (!down) b9Ready = true;
  if (down && !b9Ready && !b9Warned) {
    b9Warned = true;
    Serial.println("[WARN] B9 上电即为按下，检查 GPIO41 是否短路到 GND");
  }
  if (down && !prev) {
    downAt = now;
    longFired = false;
  }

  // 已解锁时，B9 长按 2 秒且油门为 0 才上锁；未解锁时长按切测试页
  const bool b9Armed = (uiMode == UI_RC) && rcArmed;
  if (down && b9Ready && b9Armed && !longFired) {
    uint32_t p = (now - downAt) * 100 / B9_LONG_MS;
    rcB9Progress = (uint8_t)(p > 100 ? 100 : p);
  }
  if (down && b9Ready && !longFired && now - downAt >= B9_LONG_MS) {
    longFired = true;
    if (uiMode == UI_RC) {
      if (rcArmed) {
        if (rcThrottle < 1.0f) {
          rcArmSeq = true;
          rcArmSeqDisarm = true;
          rcArmSeqStart = now;
          rcArm0Logged = false;
          beep(120);
          Serial.println("[GEST] B9 长按上锁");
        } else {
          Serial.println("[GEST] 油门未归零，禁止上锁");
        }
      } else {
        uiMode = UI_TEST;
        Serial.println("[UI] mode=TEST");
      }
    } else if (uiMode == UI_TEST) {
      uiMode = UI_RC;
      Serial.println("[UI] mode=RC");
    }
  }
  if (!down) rcB9Progress = 0;

  if (!down && prev && !longFired) {
    if (uiMode == UI_RC) {
      rcSprayOn = !rcSprayOn;
      beep(20);
      Serial.printf("[RC] spray %s level=%d\n", rcSprayOn ? "ON" : "OFF", rcSprayLevel);
    } else if (uiMode == UI_GAME) {
      uiMode = UI_MENU;
    } else if (uiMode == UI_MENU) {
      uiMode = UI_TEST;
    }
  }
  prev = down;
}

// 飞控 10Hz 回遥测：TLM:armed,alt_cm,vario_cm,sats,roll_t,pitch_t,yaw_t,spd_dm,fix[,flags]
// 全整数下发，接收端只做除法和移位，避免浮点解析的不确定性
static volatile int rcArmFlags = 0;   // 禁止解锁标志位（bit 含义见下方 armFlagText）
static volatile uint32_t rcArmFlagsMs = 0;

static char armFlagBuf[24];   // 未知原因时存放原始码文本
static const char* armFlagText(int flags) {
  if (flags & (1 << 0)) return "陀螺仪异常";
  if (flags & (1 << 12)) return "校准中";
  if (flags & (1 << 8)) return "倾角过大";
  if (flags & (1 << 7)) return "油门未归零";
  if (flags & (1 << 1)) return "失控保护";
  if (flags & (1 << 2)) return "信号丢失";
  if (flags & (1 << 3)) return "信号丢失";
  if (flags & (1 << 4)) return "失控保护";
  if (flags & (1 << 5)) return "起飞失控";
  if (flags & (1 << 6)) return "碰撞保护";
  if (flags & (1 << 9)) return "开机保护";
  if (flags & (1 << 13)) return "CLI模式";
  if (flags & (1 << 18)) return "无卫星";
  if (flags & (1 << 21)) return "需重启";
  if (flags & (1 << 29)) return "解锁开关保护";
  if (flags) {
    snprintf(armFlagBuf, sizeof(armFlagBuf), "未知码%d", flags);
    return armFlagBuf;
  }
  return "";
}

static void onEspNowRecv(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  if (!data || len < 6) return;
  char buf[128];
  const int n = len < (int)sizeof(buf) - 1 ? len : (int)sizeof(buf) - 1;
  memcpy(buf, data, n);
  buf[n] = 0;

  int armed = 0, alt = 0, vario = 0, sats = 0, roll = 0, pitch = 0, yaw = 0, spd = 0, fix = 0, flags = 0;
  const int got = sscanf(buf, "TLM:%d,%d,%d,%d,%d,%d,%d,%d,%d,%d",
             &armed, &alt, &vario, &sats, &roll, &pitch, &yaw, &spd, &fix, &flags);
  if (got != 9 && got != 10) {
    return;
  }
  rcArmed = (armed != 0);
  rcAlt = alt / 100.0f;
  rcVario = vario / 100.0f;
  rcSats = sats;
  rcAngRoll = roll / 10.0f;
  rcAngPitch = pitch / 10.0f;
  rcAngYaw = yaw / 10.0f;
  rcSpd = spd / 10.0f;
  rcFix = fix;
  // 刚发过解锁请求却仍处于上锁态 = 解锁被拒，记下原因供 OLED 显示
  if (got == 10) {
    rcArmFlags = flags;
    if (flags && rcArmSeq) rcArmFlagsMs = millis();
  }
  rcRssi = info && info->rx_ctrl ? info->rx_ctrl->rssi : 0;
  rcStatusOk = millis();
  rcLink = true;
}

// 发送结果回调：ok/fail 计数用来判断是收不到还是发不出
static void onEspNowSend(const wifi_tx_info_t *info, esp_now_send_status_t st) {
  if (st == ESP_NOW_SEND_SUCCESS) rcTxOk++;
  else rcTxFail++;
}

// 扫到飞控 AP 后：切到同一信道，把 AP 的 MAC 加成 ESP-NOW peer
static void rcPair() {
  esp_wifi_set_channel(rcChannel, WIFI_SECOND_CHAN_NONE);
  if (esp_now_is_peer_exist(rcPeerMac)) esp_now_del_peer(rcPeerMac);
  esp_now_peer_info_t p = {};
  memcpy(p.peer_addr, rcPeerMac, 6);
  p.channel = rcChannel;
  p.ifidx = WIFI_IF_STA;
  p.encrypt = false;
  if (esp_now_add_peer(&p) != ESP_OK) {
    Serial.println("[NOW] add_peer 失败");
    return;
  }
  rcPeerValid = true;
  rcStatusOk = millis();   // 从现在开始算遥测超时，避免刚配对就被误判
  Serial.printf("[NOW] 配对 %02X:%02X:%02X:%02X:%02X:%02X ch=%d\n",
                rcPeerMac[0], rcPeerMac[1], rcPeerMac[2],
                rcPeerMac[3], rcPeerMac[4], rcPeerMac[5], (int)rcChannel);
}

// 摇杆自动归中：未解锁时，某轴静止 1.5 秒就把当前值当中位慢慢修回来。
// 这样即使开机时手没放稳、或电位器回中位置有偏差，油门也不会自己往上爬。
// 只在未解锁时动作，飞行中绝不动中位。
static void axisAutoZero(uint32_t now) {
  // 已停用：它会追着摇杆静止点缓慢挪中值，在测试页上表现为"按住不动数字
  // 自己往中点漂"，既干扰用户观察又污染行程测量。中值校正交给开机校准
  // 和一键全套校准（B2+B4）完成，足够覆盖磨损/温漂。
  (void)now;
}

static void rcLinkTick(uint32_t now) {
  axisAutoZero(now);

  // 蜂鸣只认遥测：收到第一帧才算真通
  static bool linkPrev = false;
  static uint32_t downSince = 0;
  if (rcLink && !linkPrev) {
    rcThrottle = 0.0f;
    rcArmSeq = false;
    // 只有真断过一段时间才长滴一声；抖动一下不叫，避免一直响
    if (downSince == 0 || now - downSince >= 3000) beep(250);
    Serial.println("[NOW] 链路建立，开始 50Hz 控制");
    downSince = 0;
  } else if (!rcLink && linkPrev) {
    rcThrottle = 0.0f;
    rcArmSeq = false;
    downSince = now;
    Serial.println("[NOW] 链路断开");
  }
  linkPrev = rcLink;
  if (!rcLink && downSince == 0) downSince = now;

  // 遥测中断：先断油门（安全），但**保留配对继续发**。
  // 扫描会跳信道，一扫就必然再断 2 秒，所以绝不能一断线就重扫。
  // 必须用带符号差值：回调在另一个核上可能把 rcStatusOk 写到 now 之后，
  // 无符号相减会下溢成 40 亿，导致「刚收到遥测就判超时」。
  if (rcLink && (int32_t)(now - rcStatusOk) > RC_LINK_TIMEOUT) {
    rcLink = false;
    rcThrottle = 0.0f;
    rcArmSeq = false;
    Serial.println("[NOW] 遥测超时，先保留配对继续发");
  }
  // 只有连续很久都没有遥测，才认为飞控真的不在了，重新扫描
  if (rcPeerValid && (int32_t)(now - rcStatusOk) > RC_RESCAN_TIMEOUT) {
    rcPeerValid = false;
    Serial.println("[NOW] 长时间无遥测，重新搜索飞控");
  }

  // 未连接提示：断线超过 2 秒才开始短滴，每 3 秒一次（抖动时不叫）
  static uint32_t lastNoLinkBeep = 0;
  if (!rcLink && now - downSince >= 2000 && now - lastNoLinkBeep >= 3000) {
    lastNoLinkBeep = now;
    beep(40);
  }

  // 防御：扫描或驱动可能把电台留在别的信道，发现就立刻拉回
  if (rcPeerValid) {
    static uint32_t lastChk = 0;
    if (now - lastChk >= 500) {
      lastChk = now;
      uint8_t ch = 0;
      wifi_second_chan_t sc = WIFI_SECOND_CHAN_NONE;
      esp_wifi_get_channel(&ch, &sc);
      if (ch != rcChannel) {
        Serial.printf("[NOW] 信道被切到 %d，拉回 %d\n", (int)ch, (int)rcChannel);
        esp_wifi_set_channel(rcChannel, WIFI_SECOND_CHAN_NONE);
      }
    }
  }

  if (rcPeerValid) return;

  // 异步扫描，不阻塞控制环和屏幕
  const int n = WiFi.scanComplete();
  if (n == WIFI_SCAN_RUNNING) return;
  if (n >= 0) {
    bool found = false;
    for (int i = 0; i < n; i++) {
      if (WiFi.SSID(i) != FC_AP_SSID) continue;
      memcpy(rcPeerMac, WiFi.BSSID(i), 6);
      rcChannel = (uint8_t)WiFi.channel(i);
      found = true;
      break;
    }
    WiFi.scanDelete();
    if (found) {
      rcPair();
      return;
    }
  }
  static uint32_t lastScan = 0;
  if (now - lastScan >= 2000) {
    lastScan = now;
    WiFi.scanNetworks(true, true);
  }
}

static void rcSend() {
  if (!rcPeerValid) return;
  char buf[128];
  char arm[16] = "";
  const uint32_t now = millis();
  // 没收到遥测就只发中立帧：飞控靠这一帧认识我们的 MAC，链路才能恢复
  bool neutral = rcGestureActive || !rcLink;

  if (rcArmSeq) {
    const uint32_t el = now - rcArmSeqStart;
    if (rcArmSeqDisarm) {
      snprintf(arm, sizeof(arm), "ARM:0;");
      neutral = true;
      if (!rcArm0Logged) {
        rcArm0Logged = true;
        Serial.println("[GEST] TX ARM:0 本地上锁");
      }
      if (el >= 300) rcArmSeq = false;
    } else if (el < 120) {
      // 先发 ARM:0 清掉飞控的 _disarmLatch
      snprintf(arm, sizeof(arm), "ARM:0;");
      neutral = true;
      if (!rcArm0Logged) {
        rcArm0Logged = true;
        Serial.println("[GEST] TX ARM:0 清解锁锁存");
      }
    } else if (el < 600) {
      snprintf(arm, sizeof(arm), "ARM:1;");
      neutral = true;
      if (!rcArm1Logged) {
        rcArm1Logged = true;
        Serial.println("[GEST] TX ARM:1 请求解锁");
      }
    } else {
      rcArmSeq = false;
    }
  }

  if (neutral) {
    // 解锁手势期间强制中立，避免一解锁就满舵
    snprintf(buf, sizeof(buf), "%sPIT:0;ROL:0;THR:0;YAW:0;SPR:0\n", arm);
  } else {
    // 平时不发 ARM，避免覆盖手机 APP 的解锁/上锁状态
    snprintf(buf, sizeof(buf), "%sPIT:%d;ROL:%d;THR:%d;YAW:%d;SPR:%d\n",
             arm, rcPit, rcRol, rcThr, rcYaw, rcSprayOn ? rcSprayLevel : 0);
  }
  esp_now_send(rcPeerMac, (const uint8_t*)buf, strlen(buf));
  rcPackets++;
}

static void rcDraw() {
  fbClear();
  char buf[48];
  const bool fresh = rcStatusOk != 0 && (int32_t)(millis() - rcStatusOk) < 2000;
  // 只用飞控真实状态，避免遥测断续时上锁/解锁自动跳
  const bool armed = rcArmed;

  char rssiBuf[8];
  if (rcLink) {
    int rssi = rcRssi;
    if (rssi < -99) rssi = -99;
    if (rssi > 0) rssi = 0;
    snprintf(rssiBuf, sizeof(rssiBuf), "%d", rssi);
  } else {
    snprintf(rssiBuf, sizeof(rssiBuf), "--");
  }

  // 黄色区：解锁/上锁 + 喷洒挡位/启停 + 链路 RSSI；识别手势显示 CSC，发 ARM 时显示 TX
  if (!armed && rcArmSeq) {
    snprintf(buf, sizeof(buf), "上锁 TX 链路%s", rssiBuf);
  } else if (!armed && rcGestureActive) {
    snprintf(buf, sizeof(buf), "上锁 CSC 链路%s", rssiBuf);
  } else if (rcLink && !fresh) {
    // WiFi 还在、HTTP 遥测断了：明确显示 TLM
    snprintf(buf, sizeof(buf), "%s TLM 链路%s", armed ? "解锁" : "上锁", rssiBuf);
  } else {
    snprintf(buf, sizeof(buf), "%s 喷%d%s 链路%s",
             armed ? "解锁" : "上锁", rcSprayLevel, rcSprayOn ? "开" : "关", rssiBuf);
  }
  drawMixed(2, 1, buf, 1);

  // CSC/上锁进度条：黄色区底部，走满即切换
  int barPct = rcGestProgress;
  if (rcB9Progress > barPct) barPct = rcB9Progress;
  if (barPct > 0) {
    const int w = barPct * 124 / 100;
    for (int x = 2; x < 2 + w; x++) {
      fbPixel(x, 13, 1);
      fbPixel(x, 14, 1);
    }
  }

  // 蓝色区：卫星/高度、油门/升降、速度/横滚、俯仰/航向
  if (fresh) {
    if (rcFix > 0) snprintf(buf, sizeof(buf), "卫星%02d 高度%.1f", rcSats, (double)rcAlt);
    else           snprintf(buf, sizeof(buf), "卫星-- 高度%.1f", (double)rcAlt);
  } else {
    snprintf(buf, sizeof(buf), "卫星-- 高度--.-");
  }
  drawMixed(2, 16, buf, 1);

  if (fresh) snprintf(buf, sizeof(buf), "油门%03d 升降%+.1f", rcThr, (double)rcVario);
  else       snprintf(buf, sizeof(buf), "油门%03d 升降--.-", rcThr);
  drawMixed(2, 28, buf, 1);

  // 解锁被拒：刚做过解锁手势但飞控仍上锁且带标志位 → 用被拒原因替换"速度"行显示 5 秒
  const bool armRejected = !armed && rcArmFlags != 0 && rcArmFlagsMs != 0 &&
                           (int32_t)(millis() - rcArmFlagsMs) < 5000;
  if (armRejected) {
    snprintf(buf, sizeof(buf), "被拒:%s", armFlagText(rcArmFlags));
  } else if (fresh) {
    snprintf(buf, sizeof(buf), "速度%.1f 横滚%+d", (double)rcSpd, (int)rcAngRoll);
  } else {
    snprintf(buf, sizeof(buf), "速度--.- 横滚--");
  }
  drawMixed(2, 40, buf, 1);

  if (fresh) snprintf(buf, sizeof(buf), "俯仰%+d 航向%+d", (int)rcAngPitch, (int)rcAngYaw);
  else       snprintf(buf, sizeof(buf), "俯仰-- 航向--");
  drawMixed(2, 52, buf, 1);

  oledFlush();
}

// 校准期间持续给飞控发一条命令帧（保持链路活跃），持续 ms 毫秒
static void calSend(const char* cmd, uint32_t ms) {
  if (!rcPeerValid) return;
  char buf[64];
  const uint32_t end = millis() + ms;
  while (millis() < end) {
    snprintf(buf, sizeof(buf), "%sPIT:0;ROL:0;THR:0;YAW:0;SPR:0\n", cmd);
    esp_now_send(rcPeerMac, (const uint8_t*)buf, strlen(buf));
    beepUpdate();
    delay(20);
  }
}

// 屏幕显示校准步骤提示并阻塞等待（期间正常处理蜂鸣到期）
// 每步进入时短鸣一声，让整个流程有明确的节奏反馈
static void calScreen(const char* no, const char* name, const char* hint1, const char* hint2, uint32_t ms) {
  beep(60);
  fbClear();
  fbDrawStr(2, 1, no, 1);
  fbDrawStr(2, 14, name, 1);
  fbDrawStr(2, 30, hint1, 1);
  fbDrawStr(2, 42, hint2, 1);
  oledFlush();
  waitMs(ms);
}

// 一键全套校准（阻塞约 60 秒，期间必须保持飞机上锁且不动）：
// 1. 摇杆回中（自带静置检测） 2. 陀螺零偏 3. 水平校准 4. 高度零点 5. 磁力计
static void runFullCalibration() {
  Serial.println("[CAL] ===== 一键全套校准开始 =====");

  // 1. 摇杆回中（松手检测 + 中值采样，屏显自己的提示页）
  calibrateSticks();

  // 2. 陀螺零偏：飞机完全静止
  calScreen("CAL 1/5", "GYRO", "DON'T MOVE", "WAIT 3S", 1000);
  calSend("CAL:2;", 500);
  waitMs(2500);

  // 3. 水平校准：给用户 2 秒把飞机放到水平面上
  calScreen("CAL 2/5", "LEVEL", "PLACE FLAT", "NOW", 2000);
  calSend("CAL:1;", 500);
  waitMs(2500);

  // 4. 高度零点：原地静止重采地面气压（消除开机搬运后的高度误差）
  calScreen("CAL 3/5", "BARO ZERO", "STILL", "WAIT 3S", 1000);
  calSend("CAL:4;", 500);
  waitMs(1500);

  // 5. 磁力计：缓慢绕三轴各转一圈，持续 30 秒
  calScreen("CAL 4/5", "MAG", "ROTATE 360", "SLOW ALL AXES", 1000);
  calSend("CAL:3;", 500);
  {
    char buf[64];
    for (int s = 0; s < 30; s++) {
      // 期间持续发中立帧保活
      snprintf(buf, sizeof(buf), "PIT:0;ROL:0;THR:0;YAW:0;SPR:0\n");
      if (rcPeerValid) esp_now_send(rcPeerMac, (const uint8_t*)buf, strlen(buf));
      // 进度条
      fbClear();
      fbDrawStr(2, 1, "CAL 5/5", 1);
      fbDrawStr(2, 14, "MAG: KEEP", 1);
      fbDrawStr(2, 26, "ROTATING", 1);
      snprintf(buf, sizeof(buf), "%ds/30", 30 - s);
      fbDrawStr(2, 40, buf, 1);
      const int w = (s + 1) * 124 / 30;
      for (int x = 2; x < 2 + w && x < 126; x++) { fbPixel(x, 58, 1); fbPixel(x, 59, 1); }
      oledFlush();
      if (s % 5 == 4) beep(60);   // 磁力计每 5 秒短鸣一声做进度提示
      waitMs(1000);
    }
  }

  fbClear();
  fbDrawStr(2, 1, "CAL DONE", 1);
  fbDrawStr(2, 24, "ALL OK", 1);
  oledFlush();
  beep(500);
  Serial.println("[CAL] ===== 全套校准完成 =====");
  waitMs(1500);
}

static void rcLoop(uint32_t now) {
  const uint16_t lx = readAxisCal(0);
  const uint16_t ly = readAxisCal(1);
  const uint16_t rx = readAxisCal(2);
  const uint16_t ry = readAxisCal(3);

  // 飞控真实解锁成功：短一点的长滴一声
  static bool rcArmedPrev = false;
  if (rcArmed && !rcArmedPrev) {
    beep(120);
    Serial.println("[RC] 解锁成功");
  }
  rcArmedPrev = rcArmed;

  // 遥测中断只在顶栏显示 TLM，不再蜂鸣
  const bool tlmFresh = rcStatusOk != 0 && (int32_t)(now - rcStatusOk) < 2000;
  if (rcLink && !tlmFresh) {
    static uint32_t lastTlmLog = 0;
    if (now - lastTlmLog >= 5000) {
      lastTlmLog = now;
      Serial.println("[RC] 遥测中断");
    }
  }

  // 大疆式 CSC 解锁：两杆都到水平极限 + 两杆垂直同向到底，保持 2 秒
  // 用原始 X 值判断，不受 RX 软件反转影响；内八、外八都能触发
  const uint16_t lxRaw = readStick(PIN_STICK_LX);
  const uint16_t rxRaw = readStick(PIN_STICK_RX);
  const bool xEdge = (abs((int)lxRaw - 2048) > GEST_THRESH) &&
                     (abs((int)rxRaw - 2048) > GEST_THRESH);
  const bool yEdge = (abs((int)ly - 2048) > GEST_THRESH) &&
                     (abs((int)ry - 2048) > GEST_THRESH);
  const bool armGest = xEdge && yEdge;

  // 一键全套校准手势：上锁状态同按 B2+B4 保持 1.5 秒
  if (!rcCalBusy && !rcArmed && !armGest && btnState[1] && btnState[3]) {
    if (rcCalHoldStart == 0) rcCalHoldStart = now;
    if (now - rcCalHoldStart >= 1500) {
      rcCalHoldStart = 0;
      rcCalBusy = true;       // 防止松手前重复触发；两个键都松开后复位
      beep(300);
      runFullCalibration();
    }
  } else if (!btnState[1] && !btnState[3]) {
    rcCalHoldStart = 0;
    rcCalBusy = false;
  }

  static uint32_t armGestSince = 0;
  static bool armGestFired = false;
  if (armGest) {
    if (armGestSince == 0) {
      armGestSince = now;
      Serial.println("[GEST] CSC检测中...");
    }
    const uint32_t held = now - armGestSince;
    rcGestProgress = (uint8_t)(held >= GEST_HOLD_MS ? 100 : (held * 100 / GEST_HOLD_MS));
    if (!armGestFired && held >= GEST_HOLD_MS) {
      armGestFired = true;
      if (!rcLink) {
        Serial.println("[GEST] 未连接飞控，禁止解锁");
      } else if (rcArmed) {
        Serial.println("[GEST] 飞控已解锁，忽略 CSC");
      } else {
        // 飞控没解锁就发 ARM；不使用本地假解锁
        rcArmSeq = true;
        rcArmSeqDisarm = false;
        rcArmSeqStart = now;
        rcArm0Logged = false;
        rcArm1Logged = false;
        Serial.println("[GEST] CSC解锁 ARM:0 -> ARM:1");
      }
    }
  } else {
    armGestSince = 0;
    armGestFired = false;
    rcGestProgress = 0;
  }
  // 只在“准备解锁”或“已触发解锁但还没松手”时强制中立
  rcGestureActive = armGest && (armGestFired || !rcArmed);

  // 微调键长按连发：首按 1 步，按住 0.5 秒后每 120ms 再走 1 步
  static uint32_t trimRepeatAt[6] = {0};
  for (uint8_t i = 0; i < 6; i++) {
    if (btnState[i]) {
      if (trimRepeatAt[i] == 0) {
        trimRepeatAt[i] = now + 500;
      } else if (now >= trimRepeatAt[i]) {
        rcButtonAction(i);
        trimRepeatAt[i] = now + 120;
      }
    } else {
      trimRepeatAt[i] = 0;
    }
  }

  rcPit = constrain(axisToPercent(ly) * RC_SIGN_PIT + rcTrimPit, -100, 100);
  rcRol = constrain(axisToPercent(lx) * RC_SIGN_ROL + rcTrimRoll, -100, 100);
  // 偏航死区加大到 4%：右摇杆电位器回中残余（几十个 ADC 计数）会让飞控
  // 持续收到偏航指令而"松杆还在转"，死区吃掉这点残余即可
  rcYaw = constrain(axisToPercent(rx, 100) * RC_SIGN_YAW + rcTrimYaw, -100, 100);

  // 回中保持油门：上推增加、下拉减小、回中保持
  // 用 20ms 的 dt 积分，避免 500Hz 主循环把油门飞快拉满
  static uint32_t lastThrMs = 0;
  if (!rcLink || !rcArmed) {
    rcThrottle = 0.0f;
    lastThrMs = now;
  } else {
    if (lastThrMs == 0) lastThrMs = now;
    const uint32_t dtMs = now - lastThrMs;
    if (dtMs >= 20) {
      const float dt = dtMs / 1000.0f;
      lastThrMs = now;
      // 油门动态中值：廉价弹簧摇杆有机械迟滞，从上推回中后电位器停在
      // 偏离开机中值的位置，残余被死区放不过 => 油门一直自己往下掉。
      // 检测"大幅推杆后 2 秒内、杆静止 ±40 计数超 600ms"就把该静止点
      // 认作新中值（限开机中值 ±450，防止把主动保持的爬升位置误当中值）
      static int thrDynCenter = 2048;
      static uint16_t thrStableVal = 0;
      static uint32_t thrStableSince = 0;
      static uint32_t thrPushMs = 0;
      if (abs((int)ry - thrDynCenter) > 400) thrPushMs = now;
      if (abs((int)ry - (int)thrStableVal) <= 40) {
        if (thrStableSince == 0) thrStableSince = now;
        if (now - thrStableSince >= 600 && now - thrPushMs < 2000) {
          const int target = constrain((int)ry, 1598, 2498);
          thrDynCenter += (target - thrDynCenter) / 3;
          thrStableSince = now;
        }
      } else {
        thrStableVal = ry;
        thrStableSince = 0;
      }
      const int up = ((int)ry - thrDynCenter) * RC_SIGN_THR;
      if (up > RC_THR_DEADBAND) {
        const float n = (up - RC_THR_DEADBAND) / (float)(2047 - RC_THR_DEADBAND);
        rcThrottle += n * RC_THR_RATE * dt;
      } else if (up < -RC_THR_DEADBAND) {
        const float n = (up + RC_THR_DEADBAND) / (float)(2047 - RC_THR_DEADBAND);
        rcThrottle += n * RC_THR_RATE * dt;
      }
      rcThrottle = constrain(rcThrottle, 0.0f, 100.0f);
    }
  }
  rcThr = (int)(rcThrottle + 0.5f);

  if (now - rcLastSend >= RC_SEND_MS) {
    rcLastSend = now;
    rcSend();
  }
  if (now - rcLastDraw >= RC_DRAW_MS) {
    rcLastDraw = now;
    rcDraw();
  }
  if (now - rcLastLog >= 1000) {
    rcLastLog = now;
    uint8_t ch = 0;
    wifi_second_chan_t sc = WIFI_SECOND_CHAN_NONE;
    esp_wifi_get_channel(&ch, &sc);
    Serial.printf("[RC] link=%d ch=%d tx=%lu/%lu rssi=%d armed=%d PIT=%d ROL=%d THR=%d YAW=%d SPR=%d TRM=%d/%d/%d RAW=%d/%d/%d/%d\n",
                  (int)rcLink, (int)ch, (unsigned long)rcTxOk, (unsigned long)rcTxFail,
                  (int)rcRssi, (int)rcArmed, rcPit, rcRol, rcThr, rcYaw,
                  rcSprayOn ? rcSprayLevel : 0, rcTrimPit, rcTrimRoll, rcTrimYaw,
                  lx, ly, rx, ry);
  }
  delay(2);
}

// ================= PC USB 手柄模式（插板上的原生 USB 口） =================
// 上电时同时按住「偏航微调 +」和「偏航微调 -」保持 4 秒进入。
// 进入后不初始化 WiFi / ESP-NOW，不连飞控，只做一个标准 USB HID 手柄。
#define PAD_MODE_HOLD_MS 4000
#define PAD_HOTKEY_MS    3000    // 遥控模式里双键长按 3 秒直接重启进手柄模式
#define PAD_DEADZONE     90      // 与摇杆 ADC 实测抖动(±50)匹配
#define PAD_SEND_MS      4       // 250Hz 上报
#define PAD_DRAW_MS      200

// 软件重启后 RTC 内存仍保留，用来告诉下次开机“直接进手柄模式”
RTC_NOINIT_ATTR uint32_t padBootMagic;
#define PAD_BOOT_MAGIC 0x50414421u

static bool padMode = false;
static USBHIDGamepad pad;
static int8_t padX = 0, padY = 0, padZ = 0, padRz = 0;

// 0..4095（中值 2048）→ -127..127，带回中死区
static int8_t padAxis(uint16_t v, bool invert) {
  const int d = (int)v - 2048;
  if (abs(d) < PAD_DEADZONE) return 0;
  int mag = (abs(d) - PAD_DEADZONE) * 127 / (2047 - PAD_DEADZONE);
  if (mag > 127) mag = 127;
  if ((d > 0) == invert) return (int8_t)(-mag);
  return (int8_t)mag;
}

// 上电检测：两个偏航微调键同时按住满 4 秒才进手柄模式，中途松开就回遥控
static bool padModeCheck() {
  if (digitalRead(BTN_PIN[4]) != LOW || digitalRead(BTN_PIN[5]) != LOW) return false;
  Serial.println("[PAD] 偏航微调双键按住，保持 4 秒进入 PC 手柄模式");
  const uint32_t start = millis();
  uint32_t lastDraw = 0;
  while (millis() - start < PAD_MODE_HOLD_MS) {
    if (digitalRead(BTN_PIN[4]) != LOW || digitalRead(BTN_PIN[5]) != LOW) {
      Serial.println("[PAD] 已松开，继续遥控模式");
      return false;
    }
    if (millis() - lastDraw >= 100) {
      lastDraw = millis();
      fbClear();
      fbDrawStr(2, 1, "PC GAMEPAD MODE", 1);
      fbDrawStr(2, 18, "KEEP HOLDING", 1);
      fbDrawStr(2, 30, "YAW TRIM + / -", 1);
      const int w = (int)((millis() - start) * 124 / PAD_MODE_HOLD_MS);
      fbFillRect(2, 46, w, 8, 1);
      oledFlush();
    }
    delay(10);
  }
  return true;
}

// 遥控模式里随时可用：偏航微调双键长按 3 秒 → 重启进手柄模式。
// 这样不用卡上电那一瞬间，插好线再按也来得及。
static void padHotkeyTick(uint32_t now) {
  static uint32_t bothSince = 0;
  const bool both = (digitalRead(BTN_PIN[4]) == LOW) && (digitalRead(BTN_PIN[5]) == LOW);
  if (!both || rcArmed) {
    bothSince = 0;
    return;
  }
  if (bothSince == 0) {
    bothSince = now;
    return;
  }
  if (now - bothSince < PAD_HOTKEY_MS) return;
  Serial.println("[PAD] 偏航微调双键长按，重启进入 PC 手柄模式");
  beep(120);
  delay(150);
  buzzerOff();
  padBootMagic = PAD_BOOT_MAGIC;
  ESP.restart();
}

static void padBegin() {
  Serial.println("[PAD] 初始化 USB HID 手柄");
  pad.begin();
  USB.begin();
  beep(120); delay(150); buzzerOff();   // 进入提示音，之后手柄模式静音
  fbClear();
  fbDrawStr(2, 1, "PC GAMEPAD", 1);
  fbDrawStr(2, 14, "USB HID READY", 1);
  fbDrawStr(2, 30, "NATIVE USB PORT", 1);
  fbDrawStr(2, 42, "YAW TRIM+/- 4s", 1);
  oledFlush();
  delay(600);
}

static void padScanButtons(uint32_t now) {
  static bool rawPrev[9] = {false};
  static uint32_t rawChange[9] = {0};
  for (uint8_t i = 0; i < 9; i++) {
    const bool raw = (digitalRead(BTN_PIN[i]) == LOW);
    if (raw != rawPrev[i]) { rawPrev[i] = raw; rawChange[i] = now; }
    if (raw == btnState[i]) continue;
    if (now - rawChange[i] < 30) continue;
    btnState[i] = raw;
    Serial.printf("[BTN] %s %s\n", BTN_NAME[i], raw ? "按下" : "释放");
  }
}

static void padDraw() {
  fbClear();
  fbDrawStr(2, 1, "PC GAMEPAD", 1);
  fbDrawStr(86, 1, "USB", 1);
  char b[26];
  snprintf(b, sizeof(b), "X%+04d Y%+04d", padX, padY);
  fbDrawStr(2, 20, b, 1);
  snprintf(b, sizeof(b), "Z%+04d R%+04d", padZ, padRz);
  fbDrawStr(2, 32, b, 1);
  for (uint8_t i = 0; i < 9; i++) {
    const int16_t bx = 2 + i * 14;
    int16_t tx = bx + 4;
    if (btnState[i]) {
      fbFillRect(bx, 46, 13, 8, 1);
      fbDrawChar(tx, 46, '1' + i, 0);
    } else {
      fbDrawChar(tx, 46, '1' + i, 1);
    }
  }
  oledFlush();
}

static void padLoop() {
  const uint32_t now = millis();
  padScanButtons(now);

  static uint32_t lastSend = 0;
  if (now - lastSend >= PAD_SEND_MS) {
    lastSend = now;
    padX  = padAxis(readAxisCal(0), false);   // 左摇杆 横滚 → X
    padY  = padAxis(readAxisCal(1), true);    // 左摇杆 俯仰 → Y（HID 上为负）
    padZ  = padAxis(readAxisCal(2), false);   // 右摇杆 偏航 → Z
    padRz = padAxis(readAxisCal(3), true);    // 右摇杆 油门 → Rz（HID 上为负）
    uint32_t btns = 0;
    for (uint8_t i = 0; i < 9; i++) if (btnState[i]) btns |= (1u << i);
    pad.send(padX, padY, padZ, padRz, 0, 0, HAT_CENTER, btns);
  }

  static uint32_t lastDraw = 0;
  if (now - lastDraw >= PAD_DRAW_MS) {
    lastDraw = now;
    padDraw();
  }
  delay(1);
}

// 遥控链路初始化（只在遥控模式调用）
static void rcLinkBegin() {
  // ESP-NOW 点对点。绝不加入飞控 AP（AP 名额留给手机 APP），
  // 只用一次扫描拿到飞控 AP 的 BSSID + 信道，然后直接和飞控对发。
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  WiFi.setSleep(false);
  esp_wifi_set_ps(WIFI_PS_NONE);
  if (esp_now_init() != ESP_OK) {
    Serial.println("[NOW] ESP-NOW 初始化失败");
  } else {
    esp_now_register_recv_cb(onEspNowRecv);
    esp_now_register_send_cb(onEspNowSend);
    Serial.println("[NOW] ESP-NOW 初始化完成，扫描飞控 AP");
  }
  WiFi.scanNetworks(true, true);   // 异步扫描，不卡开机
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println();
  Serial.println("=== 护花使者遥控器 " FW_VERSION " ===");
  Serial.println("[BOOT] " __DATE__ " " __TIME__);

  analogReadResolution(12);           // 0~4095
  analogSetAttenuation(ADC_11db);     // 全量程 0~3.3V

  for (uint8_t i = 0; i < 9; i++) {
    pinMode(BTN_PIN[i], INPUT_PULLUP);   // 按键对地，内部上拉，按下LOW
    btnState[i] = false;
  }

  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);

  pinMode(PIN_OLED_CS, OUTPUT);
  pinMode(PIN_OLED_DC, OUTPUT);
  pinMode(PIN_OLED_RST, OUTPUT);
  oledInit();
  Serial.println("[INIT] OLED 初始化完成");

  // 上次是双键长按触发的重启 → 直接进手柄模式
  if (padBootMagic == PAD_BOOT_MAGIC) {
    padBootMagic = 0;
    padMode = true;
    Serial.println("[PAD] 由双键长按重启进入 PC 手柄模式");
    calibrateSticks();
    padBegin();
    return;
  }

  // 上电瞬间就按住双键也能进
  if (padModeCheck()) {
    padMode = true;
    calibrateSticks();   // 手柄同样需要准确的摇杆中值
    padBegin();
    return;
  }

  rcLinkBegin();

  // 开机版本页：看到 REMOTE RC / RC v2 才说明新固件已经烧进去
  fbClear();
  fbDrawStr(2, 1, "REMOTE RC", 1);
  fbDrawStr(2, 9, FW_VERSION, 1);
  fbDrawStr(2, 24, "ESP-NOW LINK", 1);
  drawMixed(2, 36, "内八解锁", 1);
  oledFlush();
  // 版本页停留 1.2 秒；这期间再按住双键也来得及进手柄模式，不用抢上电瞬间
  {
    const uint32_t t0 = millis();
    while (millis() - t0 < 1200) {
      if (digitalRead(BTN_PIN[4]) == LOW && digitalRead(BTN_PIN[5]) == LOW) {
        if (padModeCheck()) {
          padMode = true;
          calibrateSticks();
          padBegin();
          return;
        }
        break;
      }
      delay(10);
    }
  }

  // 开机自检：全屏点亮 0.6 秒（上黄下蓝）
  memset(frameBuf, 0xFF, BUF_SIZE);
  oledFlush();
  Serial.println("[SELFTEST] 全屏点亮：上半黄、下半蓝为正常");
  delay(600);

  // 摇杆中值校准（摇杆回中自动完成）
  calibrateSticks();

  // 蜂鸣器自检：响两短声
  Serial.println("[BUZZER] 自检：两短声");
  beep(80); delay(160); beep(80); delay(160);
}

void loop() {
  if (padMode) {
    padLoop();
    return;
  }

  // 按键消抖采样（30ms 内忽略抖动），状态变化即记录边沿事件
  uint32_t now = millis();
  static bool rawPrev[9] = {false};
  static uint32_t rawChange[9] = {0};
  for (uint8_t i = 0; i < 9; i++) {
    const bool raw = (digitalRead(BTN_PIN[i]) == LOW);
    if (raw != rawPrev[i]) {
      rawPrev[i] = raw;
      rawChange[i] = now;
    }
    if (raw == btnState[i]) continue;
    if (now - rawChange[i] < 30) continue;   // 30ms 稳定消抖，减少按钮噪声误触发
    btnState[i] = raw;
    Serial.printf("[BTN] %s %s\n", BTN_NAME[i], raw ? "按下" : "释放");
    if (raw) {
      beep(20);   // 按键确认短鸣
      if (uiMode == UI_RC && i != 8) rcButtonAction(i);
    }
  }

  // 组合键（B7喷洒+ + B8喷洒- + B4左）三键同按：测试页打开游戏菜单
  static bool prevCombo = false;
  bool comboNow = btnState[6] && btnState[7] && btnState[3];
  if (comboNow && !prevCombo && uiMode == UI_TEST) {
    uiMode = UI_MENU;
    Serial.println("[MENU] 组合键打开游戏菜单");
  }
  prevCombo = comboNow;

  beepUpdate();
  padHotkeyTick(now);
  rcLinkTick(now);
  b9Tick(now);

  if (uiMode == UI_MENU) {
    drawMenu();
    delay(15);
    return;
  }
  if (uiMode == UI_GAME) {
    if (gameSel == 0) snakeFrame();
    else marioFrame();
    delay(10);
    return;
  }
  if (uiMode == UI_RC) {
    rcLoop(now);
    return;
  }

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
