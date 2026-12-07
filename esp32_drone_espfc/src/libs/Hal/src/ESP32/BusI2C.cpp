#if defined(ESP32)

#include "Hal/BusI2C.hpp"
#include <Arduino.h>
#include <Wire.h>
#include <cstdio>

namespace {

// Hardware I2C (ESP-IDF i2c_master under the Arduino core). The upstream
// bit-banged EspWire driver does not compile against the core 3.x GPIO API
// and is slower; the proven flight controller wiring uses hardware I2C at 100kHz.
static TwoWire i2c0(0);
static TwoWire i2c1(1);

TwoWire& getI2C(size_t index)
{
  switch (index)
  {
    case 0:
      return i2c0;
    case 1:
      return i2c1;
    default:
      return i2c0;
  }
}

Hal::BusI2C busI2C0(0);
Hal::BusI2C busI2C1(1);

} // namespace

namespace Hal {

BusI2C* getBusI2C(size_t index)
{
  switch (index)
  {
    case 0:
      return &busI2C0;
    case 1:
      return &busI2C1;
    default:
      return nullptr;
  }
}

BusI2C::BusI2C(size_t index): _index(index) {}

BusType BusI2C::getType() const
{
  return BUS_I2C;
}

int BusI2C::begin(int sda, int scl, uint32_t speed)
{
  if (sda == -1 || scl == -1) return 0;

  _sda = sda;
  _scl = scl;
  _speed = speed;

  auto& dev = getI2C(_index);
  dev.begin(sda, scl, speed);
  dev.setTimeOut(50);

  return 1;
}

// 累计 I2C 错误，连续 3 次就执行总线恢复
void BusI2C::noteError()
{
  if (++_errCount < 3) return;
  recoverBus();
}

void BusI2C::recoverBus()
{
  _errCount = 0;

  auto& dev = getI2C(_index);
  dev.end();

  // 解锁流程：SDA 释放为输入，SCL 作为输出打 9 个时钟，
  // 让卡住的从机把剩余位发完并释放 SDA；随后补一个 STOP 条件。
  pinMode(_sda, INPUT_PULLUP);
  pinMode(_scl, OUTPUT);
  digitalWrite(_scl, HIGH);
  delayMicroseconds(10);
  for (int i = 0; i < 9; i++)
  {
    digitalWrite(_scl, LOW);
    delayMicroseconds(10);
    digitalWrite(_scl, HIGH);
    delayMicroseconds(10);
  }
  pinMode(_sda, OUTPUT);
  digitalWrite(_sda, LOW);
  delayMicroseconds(10);
  digitalWrite(_scl, HIGH);
  delayMicroseconds(10);
  digitalWrite(_sda, HIGH);
  delayMicroseconds(10);
  pinMode(_sda, INPUT_PULLUP);

  dev.begin(_sda, _scl, _speed);
  dev.setTimeOut(50);

  printf("[I2C] bus recovered (sda=%d scl=%d %lukHz)\n", _sda, _scl, (unsigned long)(_speed / 1000));
  fflush(stdout);
}

int8_t IRAM_ATTR BusI2C::readFast(uint8_t devAddr, uint8_t regAddr, uint8_t length, uint8_t* data)
{
  return read(devAddr, regAddr, length, data);
}

int8_t IRAM_ATTR BusI2C::read(uint8_t devAddr, uint8_t regAddr, uint8_t length, uint8_t* data)
{
  int8_t count = 0;
  uint32_t t1 = millis();

  auto& dev = getI2C(_index);

  dev.beginTransmission(devAddr);
  dev.write(regAddr);
  dev.endTransmission();
  dev.requestFrom(devAddr, length);

  for (; getI2C(_index).available() && (_timeout == 0 || millis() - t1 < _timeout); count++)
  {
    data[count] = dev.read();
  }

  if (_timeout > 0 && millis() - t1 >= _timeout && count < length) count = -1; // timeout

  if (count != length)
  {
    if (onError) onError();
    noteError();
  }

  return count;
}

bool BusI2C::write(uint8_t devAddr, uint8_t regAddr, uint8_t length, const uint8_t* data)
{
  auto& dev = getI2C(_index);

  dev.beginTransmission(devAddr);
  dev.write((uint8_t)regAddr); // send address
  for (uint8_t i = 0; i < length; i++)
  {
    dev.write(data[i]);
  }
  uint8_t status = dev.endTransmission();

  if (status != 0)
  {
    if (onError) onError();
    noteError();
  }

  return status == 0;
}

} // namespace Hal

#endif
