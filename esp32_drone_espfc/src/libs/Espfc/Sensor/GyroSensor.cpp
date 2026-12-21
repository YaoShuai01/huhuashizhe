
#include "Sensor/GyroSensor.hpp"
#include "Hal/FastCode.hpp"
#include "Hal/Platform.hpp"
#include "Hal/Time.hpp"
#include "Utils/FilterHelper.hpp"
#include "Utils/Sma.ipp"

namespace Espfc::Sensor {

static constexpr float ESPFC_FUZZY_ACCEL_ZERO = 0.05f;
static constexpr float ESPFC_FUZZY_GYRO_ZERO = 0.20f;

GyroSensor::GyroSensor(Model& model): _dyn_notch_denom(1), _model(model) {}

GyroSensor::~GyroSensor() {}

int GyroSensor::begin()
{
  _gyro = _model.state.gyro.dev;
  if (!_gyro) return 0;

  _gyro->setDLPFMode(_model.config.gyro.dlpf);
  _gyro->setRate(_gyro->getRate());

  reload(MODEL_CHANGE_FILTER);

  _model.state.gyro.calibrationState = CALIBRATION_START; // calibrate gyro on start
  _model.state.gyro.calibrationRate = _model.state.loopTimer.rate;
  _model.state.gyro.biasAlpha = 5.0f / _model.state.gyro.calibrationRate;

  _model.logger.info()
      .log("GYRO INIT")
      .log(Device::GyroDevice::getName(_gyro->getType()))
      .log(_gyro->getAddress())
      .log(_model.config.gyro.dlpf)
      .log(_gyro->getRate())
      .log(_model.state.gyro.timer.rate)
      .logln(_model.state.gyro.timer.interval);

  return 1;
}

int GyroSensor::reload(ModelChangeEvent event)
{
  const uint32_t gyroFilterRate = _model.state.gyro.timer.rate;
  const uint32_t loopFilterRate = _model.state.loopTimer.rate;
  auto& gyroState = _model.state.gyro;

  switch (event)
  {
    case MODEL_CHANGE_FILTER:
      _model.state.gyro.scale = Utils::toRad(2000.f) / 32768.f;

      _sma.begin(_model.config.loopSync);
      _dyn_notch_denom = std::max((uint32_t)1, _model.state.loopTimer.rate / 1000);
      _dyn_notch_sma.begin(_dyn_notch_denom);
      _dyn_notch_count = std::min((size_t)_model.config.gyro.dynamicFilter.count, DYN_NOTCH_COUNT_MAX);
      _dyn_notch_enabled = _dyn_notch_count > 0 && _model.state.loopTimer.rate >= DynamicFilterConfig::MIN_FREQ;
      _dyn_notch_debug = _model.config.debug.mode == DEBUG_FFT_FREQ || _model.config.debug.mode == DEBUG_FFT_TIME;

      _rpm_enabled = _model.config.gyro.rpmFilter.harmonics > 0 && _model.config.output.dshotTelemetry;
      _rpm_motor_index = 0;
      _rpm_fade_inv = 1.0f / _model.config.gyro.rpmFilter.fade;
      _rpm_min_freq = _model.config.gyro.rpmFilter.minFreq;
      _rpm_max_freq = 0.48f * _model.state.loopTimer.rate;
      _rpm_q = _model.config.gyro.rpmFilter.q * 0.01f;

      for (size_t i = 0; i < RPM_FILTER_HARMONICS_COUNT; i++)
      {
        _rpm_weights[i] = std::clamp(0.01f * _model.config.gyro.rpmFilter.weights[i], 0.0f, 1.0f);
      }

      for (size_t i = 0; i < AXIS_COUNT_RPY; i++)
      {
        // lpf filters
        if (_model.config.gyro.dynLpfFilter.cutoff > 0)
        {
          gyroState.filter[i].begin(
              {(FilterType)_model.config.gyro.filter.type, _model.config.gyro.dynLpfFilter.cutoff}, loopFilterRate);
        }
        else
        {
          gyroState.filter[i].begin(_model.config.gyro.filter, loopFilterRate);
        }
        gyroState.filter2[i].begin(_model.config.gyro.filter2, loopFilterRate);
        gyroState.filter3[i].begin(_model.config.gyro.filter3, gyroFilterRate);
        // rpm filters
        for (size_t m = 0; m < RPM_FILTER_MOTOR_MAX; m++)
        {
          gyroState.rpmFreqFilter[m].begin({FILTER_PT1, _model.config.gyro.rpmFilter.freqLpf}, loopFilterRate);
          for (size_t n = 0; n < _model.config.gyro.rpmFilter.harmonics; n++)
          {
            int center = Utils::mapi(m * RPM_FILTER_HARMONICS_COUNT + n, 0,
                                     RPM_FILTER_MOTOR_MAX * _model.config.gyro.rpmFilter.harmonics,
                                     _model.config.gyro.rpmFilter.minFreq, loopFilterRate / 2);
            gyroState.rpmFilter[m][n][i].begin(FilterConfig(FILTER_NOTCH_DF1, center, center * 0.98f), loopFilterRate);
          }
        }
        // dynamic notch filters
        if (_dyn_notch_enabled)
        {
          for (size_t p = 0; p < _dyn_notch_count; p++)
          {
            gyroState.dynNotchFilter[p][i].begin(FilterConfig(FILTER_NOTCH_DF1, 400, 380), gyroFilterRate);
          }
        }
        // static notches
        gyroState.notch1Filter[i].begin(_model.config.gyro.notch1Filter, gyroFilterRate);
        gyroState.notch2Filter[i].begin(_model.config.gyro.notch2Filter, gyroFilterRate);

#ifdef ESPFC_HAL_DSP
        _fft[i].begin(_model.state.loopTimer.rate / _dyn_notch_denom, _model.config.gyro.dynamicFilter, i);
#else
        _freqAnalyzer[i].begin(_model.state.loopTimer.rate / _dyn_notch_denom, _model.config.gyro.dynamicFilter);
#endif
      }
      break;
    default:
      break;
  }

  return 1;
}

int FAST_CODE_ATTR GyroSensor::read()
{
  if (!_model.gyroActive()) return 0;

  Utils::Stats::Measure measure(_model.state.stats, COUNTER_GYRO_READ);

  if (!_gyro->readGyro(_model.state.gyro.raw))
  {
    // I2C 读失败：保持上一帧数据（填 0 会把姿态瞬间拉飞），
    // 但连续失败约 100ms 说明器件已经停止响应（电源跌落复位回 sleep 或
    // 总线被锁死），此时重新初始化器件；总线本身由 BusI2C::recoverBus 解锁。
    // 历史问题：以前这里完全不检查返回值，读失败时静默沿用旧值，
    // 表现为"横滚俯仰数据定格、打杆无效、电机保持最后输出"。
    if (++_failCount >= 50)
    {
      _failCount = 0;
      _gyro->reboot();
      _gyro->setDLPFMode(_model.config.gyro.dlpf);
      _gyro->setRate(_gyro->getRate());
    }
    return 0;
  }
  _failCount = 0;

  VectorFloat input = static_cast<VectorFloat>(_model.state.gyro.raw) * _model.state.gyro.scale;
  align(input, _model.config.gyro.align);
  input = _model.state.boardAlignment.apply(input);

  if (_model.config.gyro.filter3.freq)
  {
    _model.state.gyro.sampled = Utils::applyFilter(_model.state.gyro.filter3, input);
  }
  else
  {
    _model.state.gyro.sampled = _sma.update(input);
  }

  return 1;
}

int FAST_CODE_ATTR GyroSensor::filter()
{
  if (!_model.gyroActive()) return 0;

  Utils::Stats::Measure measure(_model.state.stats, COUNTER_GYRO_FILTER);

  _model.state.gyro.adc = _model.state.gyro.sampled;

  calibrate();

  _model.state.gyro.scaled = _model.state.gyro.adc; // must be after calibration

  for (size_t i = 0; i < AXIS_COUNT_RPY; ++i)
  {
    _model.setDebug(DEBUG_GYRO_RAW, i, _model.state.gyro.raw[i]);
  }

  _model.setDebug(DEBUG_GYRO_SAMPLE, 0, lrintf(Utils::toDeg(_model.state.gyro.adc[_model.config.debug.axis])));

  _model.state.gyro.adc = Utils::applyFilter(_model.state.gyro.filter2, _model.state.gyro.adc);

  _model.setDebug(DEBUG_GYRO_SAMPLE, 1, lrintf(Utils::toDeg(_model.state.gyro.adc[_model.config.debug.axis])));

  if (_rpm_enabled)
  {
    for (size_t m = 0; m < RPM_FILTER_MOTOR_MAX; m++)
    {
      for (size_t n = 0; n < _model.config.gyro.rpmFilter.harmonics; n++)
      {
        _model.state.gyro.adc = Utils::applyFilter(_model.state.gyro.rpmFilter[m][n], _model.state.gyro.adc);
      }
    }
  }

  _model.setDebug(DEBUG_GYRO_SAMPLE, 2, lrintf(Utils::toDeg(_model.state.gyro.adc[_model.config.debug.axis])));

  _model.state.gyro.adc = Utils::applyFilter(_model.state.gyro.notch1Filter, _model.state.gyro.adc);
  _model.state.gyro.adc = Utils::applyFilter(_model.state.gyro.notch2Filter, _model.state.gyro.adc);
  _model.state.gyro.adc = Utils::applyFilter(_model.state.gyro.filter, _model.state.gyro.adc);

  _model.setDebug(DEBUG_GYRO_SAMPLE, 3, lrintf(Utils::toDeg(_model.state.gyro.adc[_model.config.debug.axis])));

  if (_dyn_notch_enabled || _dyn_notch_debug)
  {
    _model.state.gyro.dynNotch = _dyn_notch_sma.update(_model.state.gyro.adc);
  }

  if (_dyn_notch_enabled)
  {
    for (size_t p = 0; p < _dyn_notch_count; p++)
    {
      _model.state.gyro.adc = Utils::applyFilter(_model.state.gyro.dynNotchFilter[p], _model.state.gyro.adc);
    }
  }

  for (size_t i = 0; i < AXIS_COUNT_RPY; ++i)
  {
    _model.setDebug(DEBUG_GYRO_FILTERED, i, lrintf(Utils::toDeg(_model.state.gyro.adc[i])));
  }

  if (_model.accelActive())
  {
    _model.state.attitude.rate = Utils::applyFilter(_model.state.attitude.filter, _model.state.gyro.adc);
  }

  return 1;
}

void FAST_CODE_ATTR GyroSensor::postLoop()
{
  rpmFilterUpdate();
  dynNotchFilterUpdate();
}

void FAST_CODE_ATTR GyroSensor::rpmFilterUpdate()
{
  if (!_rpm_enabled) return;

  Utils::Stats::Measure measure(_model.state.stats, COUNTER_RPM_UPDATE);

  const float motorFreq = _model.state.output.telemetry.freq[_rpm_motor_index];
  for (size_t n = 0; n < _model.config.gyro.rpmFilter.harmonics; n++)
  {
    const float freq = std::clamp(motorFreq * (n + 1), _rpm_min_freq, _rpm_max_freq);
    const float freqMargin = freq - _rpm_min_freq;
    float weight = _rpm_weights[n];
    if (freqMargin < _model.config.gyro.rpmFilter.fade)
    {
      weight *= freqMargin * _rpm_fade_inv;
    }
    _model.state.gyro.rpmFilter[_rpm_motor_index][n][0].reconfigure(freq, freq, _rpm_q, weight);
    for (size_t i = 1; i < AXIS_COUNT_RPY; ++i)
    {
      // copy coefs from roll to pitch and yaw
      _model.state.gyro.rpmFilter[_rpm_motor_index][n][i].reconfigure(
          _model.state.gyro.rpmFilter[_rpm_motor_index][n][0]);
    }
  }

  _model.setDebug(DEBUG_RPM_FILTER, _rpm_motor_index, lrintf(_model.state.output.telemetry.freq[_rpm_motor_index]));

  _rpm_motor_index++;
  if (_rpm_motor_index >= RPM_FILTER_MOTOR_MAX)
  {
    _rpm_motor_index = 0;
  }
}

void FAST_CODE_ATTR GyroSensor::dynNotchFilterUpdate()
{
  if (!_model.gyroActive()) return;
  if (_model.state.loopTimer.rate < DynamicFilterConfig::MIN_FREQ) return;

  if (_dyn_notch_enabled || _dyn_notch_debug)
  {
    Utils::Stats::Measure measure(_model.state.stats, COUNTER_GYRO_FFT);

    const float q = _model.config.gyro.dynamicFilter.q * 0.01;
    bool feed = _model.state.loopTimer.iteration % _dyn_notch_denom == 0;
    bool update = _model.state.gyro.dynamicFilterTimer.check();

    for (size_t i = 0; i < AXIS_COUNT_RPY; ++i)
    {
#ifdef ESPFC_HAL_DSP
      (void)update;
      if (feed)
      {
        uint32_t startTime = micros();
        int status = _fft[i].update(_model.state.gyro.dynNotch[i]);
        if (_model.config.debug.mode == DEBUG_FFT_TIME)
        {
          if (i == 0) _model.state.debug[0] = status;
          _model.state.debug[i + 1] = micros() - startTime;
        }
        if (_model.config.debug.mode == DEBUG_FFT_FREQ && i == _model.config.debug.axis)
        {
          _model.state.debug[0] = lrintf(_model.state.gyro.dynNotch[i]);
          for (size_t p = 0; p < 4; p++)
          {
            _model.state.debug[p + 1] = lrintf(_fft[i].peaks[p].freq);
          }
        }
        if (_dyn_notch_enabled && status)
        {
          for (size_t p = 0; p < _dyn_notch_count; p++)
          {
            float freq = _fft[i].peaks[p].freq;
            if (freq >= _model.config.gyro.dynamicFilter.min_freq && freq <= _model.config.gyro.dynamicFilter.max_freq)
            {
              _model.state.gyro.dynNotchFilter[p][i].reconfigure(freq, freq, q);
            }
          }
        }
      }
#else
      if (feed)
      {
        uint32_t startTime = micros();
        _freqAnalyzer[i].update(_model.state.gyro.dynNotch[i]);
        float freq = _freqAnalyzer[i].freq;
        if (_model.config.debug.mode == DEBUG_FFT_TIME)
        {
          if (i == 0) _model.state.debug[0] = update;
          _model.state.debug[i + 1] = micros() - startTime;
        }
        if (_model.config.debug.mode == DEBUG_FFT_FREQ)
        {
          if (update) _model.state.debug[i] = lrintf(freq);
          if (i == _model.config.debug.axis)
          {
            _model.state.debug[3] = lrintf(Utils::toDeg(_model.state.gyro.dynNotch[i]));
          }
        }
        if (_dyn_notch_enabled && update)
        {
          if (freq >= _model.config.gyro.dynamicFilter.min_freq && freq <= _model.config.gyro.dynamicFilter.max_freq)
          {
            for (size_t p = 0; p < _dyn_notch_count; p++)
            {
              size_t x = (p + i) % 3;
              int harmonic = (p / 3) + 1;
              int16_t f = std::clamp((int16_t)lrintf(freq * harmonic), _model.config.gyro.dynamicFilter.min_freq,
                                     _model.config.gyro.dynamicFilter.max_freq);
              _model.state.gyro.dynNotchFilter[p][x].reconfigure(f, f, q);
            }
          }
        }
      }
#endif
    }
  }
}

void FAST_CODE_ATTR GyroSensor::calibrate()
{
  switch (_model.state.gyro.calibrationState)
  {
    case CALIBRATION_IDLE:
      _model.state.gyro.adc -= _model.state.gyro.bias;
      break;
    case CALIBRATION_START:
      //_model.state.gyro.bias = VectorFloat();
      _model.state.gyro.biasSamples = 2 * _model.state.gyro.calibrationRate;
      _model.state.gyro.calibrationState = CALIBRATION_UPDATE;
      // 参考 Crazyflie：清零静止性统计，重新开始采样
      _model.state.gyro.bias = VectorFloat();
      _calibSum = VectorFloat();
      _calibSumSq = VectorFloat();
      _calibAccepted = 0;
      _calibTicks = 0;
      _calibRetry = 0;
      break;
    case CALIBRATION_UPDATE: {
      auto accel = _model.state.accel.adc.fetch();
      VectorFloat deltaAccel = accel - _model.state.accel.prev;
      _model.state.accel.prev = accel;
      _calibTicks++;
      if (deltaAccel.getMagnitude() < ESPFC_FUZZY_ACCEL_ZERO &&
          _model.state.gyro.adc.getMagnitude() < ESPFC_FUZZY_GYRO_ZERO)
      {
        _model.state.gyro.bias += (_model.state.gyro.adc - _model.state.gyro.bias) * _model.state.gyro.biasAlpha;
        // 记录均值/平方和，用于采样结束后判断这轮样本是否真的静止
        for (size_t i = 0; i < AXIS_COUNT_RPY; i++)
        {
          _calibSum.set(i, _calibSum[i] + _model.state.gyro.adc[i]);
          _calibSumSq.set(i, _calibSumSq[i] + _model.state.gyro.adc[i] * _model.state.gyro.adc[i]);
        }
        _calibAccepted++;
        _model.state.gyro.biasSamples--;
      }
      if (_model.state.gyro.biasSamples <= 0)
      {
        // Crazyflie 式方差检验：方差 = E[x^2] - (E[x])^2
        bool noisy = false;
        if (_calibAccepted > 16)
        {
          const float n = (float)_calibAccepted;
          for (size_t i = 0; i < AXIS_COUNT_RPY; i++)
          {
            const float mean = _calibSum[i] / n;
            const float var = _calibSumSq[i] / n - mean * mean;
            if (var > 0.001f) noisy = true;   // 标准差 > ~1.8 deg/s 视为没静止
          }
        }
        if (noisy && _calibRetry < 3)
        {
          // 采样期间飞机在动：丢弃这轮重新采，避免把晃动混进零偏
          _calibRetry++;
          _model.state.gyro.biasSamples = 2 * _model.state.gyro.calibrationRate;
          _model.state.gyro.bias = VectorFloat();
          _calibSum = VectorFloat();
          _calibSumSq = VectorFloat();
          _calibAccepted = 0;
        }
        else
        {
          _model.state.gyro.calibrationState = CALIBRATION_APPLY;
        }
      }
      else if (_calibTicks > 6000)
      {
        // 超时兜底（约 12 秒 @500Hz）：飞机一直在轻微晃动导致样本采不满，
        // 不能再卡着不给解锁，按已有样本接受
        _model.state.gyro.calibrationState = CALIBRATION_APPLY;
      }
    }
    break;
    case CALIBRATION_APPLY:
      _model.state.gyro.calibrationState = CALIBRATION_SAVE;
      break;
    case CALIBRATION_SAVE:
      _model.finishCalibration();
      _model.state.gyro.calibrationState = CALIBRATION_IDLE;
      break;
    default:
      _model.state.gyro.calibrationState = CALIBRATION_IDLE;
      break;
  }
}

} // namespace Espfc::Sensor
