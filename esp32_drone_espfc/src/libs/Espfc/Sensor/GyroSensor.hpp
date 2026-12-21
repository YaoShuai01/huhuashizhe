#ifndef HHHS_LIBS_ESPFC_SENSOR_GYROSENSOR_HPP_
#define HHHS_LIBS_ESPFC_SENSOR_GYROSENSOR_HPP_

#include "Device/GyroDevice.hpp"
#include "Hal/Platform.hpp"
#include "Model.hpp"
#include "Sensor/BaseSensor.hpp"
#include "Utils/Sma.hpp"
#ifdef ESPFC_HAL_DSP
#include "Utils/FFTAnalyzer.hpp"
#else
#include "Utils/FreqAnalyzer.hpp"
#endif

namespace Espfc {

namespace Sensor {

class GyroSensor : public BaseSensor
{
public:
  GyroSensor(Model& model);
  ~GyroSensor();

  int begin();
  int reload(ModelChangeEvent event);

  int read();
  int filter();
  void postLoop();
  void rpmFilterUpdate();
  void dynNotchFilterUpdate();

private:
  void calibrate();

  Utils::Sma<VectorFloat, 8> _sma;
  Utils::Sma<VectorFloat, 8> _dyn_notch_sma;
  size_t _dyn_notch_denom;
  size_t _dyn_notch_count;
  bool _dyn_notch_enabled;
  bool _dyn_notch_debug;
  bool _rpm_enabled;
  size_t _rpm_motor_index;
  float _rpm_weights[3];
  float _rpm_fade_inv;
  float _rpm_min_freq;
  float _rpm_max_freq;
  float _rpm_q;

  Model& _model;
  Device::GyroDevice* _gyro;
  uint32_t _failCount = 0;   // 连续 I2C 读失败次数

  // 陀螺零偏校准的静止性统计（参考 Crazyflie：用方差判定是否真的静止）。
  // 只统计通过静止门槛的样本；采满后若方差超阈值就重采，最多重试 3 次，
  // 并设超时兜底，避免飞机一直在轻微晃动时校准永远无法完成。
  VectorFloat _calibSum;
  VectorFloat _calibSumSq;
  uint32_t _calibAccepted = 0;
  uint32_t _calibTicks = 0;
  uint8_t _calibRetry = 0;

#ifdef ESPFC_HAL_DSP
  Utils::FFTAnalyzer _fft[3];
#else
  Utils::FreqAnalyzer _freqAnalyzer[3];
#endif
};

} // namespace Sensor

} // namespace Espfc
#endif // HHHS_LIBS_ESPFC_SENSOR_GYROSENSOR_HPP_
