#ifndef HHHS_LIBS_HAL_INCLUDE_HAL_BUSI2C_HPP_
#define HHHS_LIBS_HAL_INCLUDE_HAL_BUSI2C_HPP_

#include "Hal/BusDevice.hpp"
#include <cstddef>

namespace Hal {

class BusI2C : public BusDevice
{
public:
  BusI2C(size_t index);
  BusType getType() const override;

  int begin(int sda, int scl, uint32_t speed);
  int8_t readFast(uint8_t devAddr, uint8_t regAddr, uint8_t length, uint8_t* data) override;
  int8_t read(uint8_t devAddr, uint8_t regAddr, uint8_t length, uint8_t* data) override;
  bool write(uint8_t devAddr, uint8_t regAddr, uint8_t length, const uint8_t* data) override;

private:
  // I2C 总线锁死恢复：从机在传输中被干扰时可能把 SDA 拉低不放，
  // 主机此后每次传输都失败。必须手动发 9 个 SCL 时钟 + STOP 才能解锁。
  void recoverBus();
  void noteError();

  size_t _index;
  int _sda = -1;
  int _scl = -1;
  uint32_t _speed = 100000;
  uint32_t _errCount = 0;
};

BusI2C* getBusI2C(size_t index);

} // namespace Hal
#endif // HHHS_LIBS_HAL_INCLUDE_HAL_BUSI2C_HPP_
