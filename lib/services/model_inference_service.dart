import 'dart:async';
import 'dart:io';
import 'dart:isolate';
import 'dart:math' as math;

import 'package:camera/camera.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:tflite_flutter/tflite_flutter.dart';

/// 分类模型推理结果
///
/// 当前使用整帧分类模型（输出类别+置信度）。
/// 预留 boxes 字段：后续升级检测模型后，此处将携带
/// 真实标注框坐标（归一化0~1），UI层直接绘制框选标注。
class InferenceResult {
  final int topIndex;
  final double topConfidence;
  final List<double> probabilities;
  final List<DetectionBox> boxes;

  const InferenceResult({
    required this.topIndex,
    required this.topConfidence,
    required this.probabilities,
    this.boxes = const [],
  });
}

/// 检测框（归一化坐标0~1，预留检测模型升级用）
class DetectionBox {
  final int classIndex;
  final double confidence;
  final double xMin, yMin, xMax, yMax;

  const DetectionBox({
    required this.classIndex,
    required this.confidence,
    required this.xMin,
    required this.yMin,
    required this.xMax,
    required this.yMax,
  });
}

/// YUV→RGB帧转换+TFLite推理常驻后台isolate引擎
///
/// v2.4.1性能优化：此前每帧在主线程执行推理（CPU 100~300ms），导致
/// 摄像头开启后出现周期性卡顿。现改为单常驻isolate：
///   主线程只拷贝相机帧字节 → 后台isolate完成YUV转换与推理 → 回调返回结果。
/// 主线程在整帧处理期间完全不阻塞，消除周期性卡顿。
class ModelInferenceService {
  Isolate? _isolate;
  SendPort? _toIsolate;
  ReceivePort? _fromIsolate;
  ReceivePort? _errorPort;
  Completer<bool>? _initCompleter;
  final Map<int, void Function(InferenceResult)> _pending = {};
  int _reqId = 0;
  bool _loaded = false;
  bool _loading = false;
  String? _loadedAsset;

  bool get isLoaded => _loaded;
  bool get isBusy => _pending.isNotEmpty; // 上一帧未算完时跳过新帧
  bool get hasBoxOutput => false; // 检测模型升级后返回true

  /// 加载指定模型并启动常驻推理isolate。
  /// [assetPath] 内置模型 asset 路径；[filePath] 热更新模型本地文件路径，二选一。
  /// 若已加载其他模型，会先销毁旧isolate再加载新模型（切换）。
  Future<bool> load({
    String? assetPath,
    String? filePath,
    required int inputSize,
  }) async {
    assert((assetPath == null) != (filePath == null), 'assetPath 与 filePath 必须二选一');
    final key = assetPath ?? filePath!;
    if (_loaded && _loadedAsset == key) return true;
    if (_loading) return false;
    _loading = true;
    // 切换模型：先彻底清理旧引擎
    dispose();
    try {
      Uint8List bytes;
      if (filePath != null) {
        // 热更新模型：直接读本地文件
        bytes = await File(filePath).readAsBytes();
      } else {
        // 内置模型：主isolate读取asset（rootBundle仅主isolate可用），buffer跨isolate传递
        final data = await rootBundle.load(assetPath!);
        bytes = Uint8List.view(data.buffer, data.offsetInBytes, data.lengthInBytes);
      }

      _fromIsolate = ReceivePort();
      _errorPort = ReceivePort();
      _fromIsolate!.listen(_onMessage);
      _errorPort!.listen((msg) {
        debugPrint('[Inference] isolate错误: $msg');
      });
      _initCompleter = Completer<bool>();
      _isolate = await Isolate.spawn(
        _isolateMain,
        _IsolateInit(bytes, _fromIsolate!.sendPort, inputSize),
        onError: _errorPort!.sendPort,
        errorsAreFatal: false,
      );
      _loaded = await _initCompleter!.future
          .timeout(const Duration(seconds: 30), onTimeout: () => false);
      _loadedAsset = _loaded ? key : null;
      debugPrint('[Inference] 后台推理isolate就绪: $_loaded ($key)');
      return _loaded;
    } catch (e) {
      debugPrint('[Inference] 加载失败: $e');
      _loaded = false;
      _loadedAsset = null;
      return false;
    } finally {
      _loading = false;
    }
  }

  void _onMessage(dynamic msg) {
    if (msg is _Ready) {
      _toIsolate = msg.port;
      _initCompleter?.complete(true);
    } else if (msg is _InitFailed) {
      if (!(_initCompleter?.isCompleted ?? true)) {
        _initCompleter?.complete(false);
      }
    } else if (msg is _Reply) {
      final cb = _pending.remove(msg.id);
      if (cb != null) cb(msg.result);
    } else if (msg is _Error) {
      // 推理失败：丢弃该帧回调即可，保持_pending清空让后续帧继续
      _pending.remove(msg.id);
    }
  }

  /// 提交一帧（YUV快照），在后台isolate完成转换+推理，结果回调返回。
  /// 上一帧未完成时直接跳过本帧（防积压）。
  void inferAsync(FrameSnapshot snapshot, void Function(InferenceResult) onDone) {
    if (!_loaded || _toIsolate == null) return;
    if (_pending.isNotEmpty) return;
    final id = _reqId++;
    _pending[id] = onDone;
    _toIsolate!.send(_Request(id, snapshot));
  }

  void dispose() {
    _isolate?.kill(priority: Isolate.beforeNextEvent);
    _isolate = null;
    _fromIsolate?.close();
    _errorPort?.close();
    _fromIsolate = null;
    _errorPort = null;
    _toIsolate = null;
    _pending.clear();
    _loaded = false;
  }

  // ---------------- 后台isolate侧 ----------------

  static Future<void> _isolateMain(_IsolateInit init) async {
    try {
      // 后台isolate内启用GPU/NNAPI，失败回退CPU
      // 注意：三级回退必须记录"实际生效"的后端名，否则日志会把GPU/NNAPI也报成CPU
      Interpreter? interpreter;
      var backend = 'CPU';
      try {
        final options = InterpreterOptions()..threads = 4;
        options.addDelegate(GpuDelegateV2());
        interpreter = Interpreter.fromBuffer(init.modelBytes, options: options);
        backend = 'GPU';
      } catch (e) {
        debugPrint('[Inference] GPU Delegate 不可用，降级: $e');
        interpreter = null;
      }
      if (interpreter == null) {
        try {
          final options = InterpreterOptions()
            ..threads = 4
            ..useNnApiForAndroid = true;
          interpreter = Interpreter.fromBuffer(init.modelBytes, options: options);
          backend = 'NNAPI';
        } catch (e) {
          debugPrint('[Inference] NNAPI 不可用，降级: $e');
          interpreter = null;
        }
      }
      if (interpreter == null) {
        // XNNPACK 与 CPU 内核在同一个 .so 内，不依赖 GPU/驱动，
        // 是 MTK 等机型上最稳的加速路径；失败不影响后续 CPU 回退
        try {
          final options = InterpreterOptions()
            ..threads = 4
            ..addDelegate(
                XNNPackDelegate(options: XNNPackDelegateOptions(numThreads: 4)));
          interpreter = Interpreter.fromBuffer(init.modelBytes, options: options);
          backend = 'XNNPACK';
        } catch (e) {
          debugPrint('[Inference] XNNPACK 不可用，降级: $e');
          interpreter = null;
        }
      }
      interpreter ??= Interpreter.fromBuffer(
        init.modelBytes,
        options: InterpreterOptions()..threads = 4,
      );
      debugPrint('[Inference] 兼容性测试结果：推理后端=$backend '
          '(优先级 GPU > NNAPI > XNNPACK > CPU，模型 ${init.modelBytes.lengthInBytes ~/ 1024} KB)');

      final numClasses = interpreter.getOutputTensor(0).shape.last;
      // v2.5.0性能修复：输入必须用连续 Float32List + buffer 直传。
      // 此前用4层嵌套 List，tflite_flutter 的 convertObjectToBytes 会把每个 float
      // 逐元素装箱、再 addAll 进 List<int>（320×320×3 共 30.7 万个元素），
      // 实测真机单帧 380~470ms 几乎全耗在这一步，推理本身只占几十毫秒。
      final size = init.inputSize;
      final input = Float32List(size * size * 3);
      final output = Float32List(numClasses);

      final port = ReceivePort();
      init.replyPort.send(_Ready(port.sendPort));
      // 单帧推理耗时统计：前3帧逐帧打印，之后每20帧打印一次均值，
      // 用于真机性能取证（adb logcat -s flutter），避免每帧刷屏
      var frames = 0;
      var sumMs = 0.0;
      port.listen((msg) {
        if (msg is! _Request) return;
        try {
          final rgb = msg.snapshot.toRgbResized(size);
          // rgb 本身就是行主序 NHWC 展开，直接顺序写入即可
          for (var i = 0; i < input.length; i++) {
            input[i] = rgb[i] / 255.0;
          }
          final sw = Stopwatch()..start();
          interpreter!.run(input.buffer, output.buffer);
          sw.stop();
          final ms = sw.elapsedMicroseconds / 1000.0;
          frames++;
          sumMs += ms;
          if (frames <= 3 || frames % 20 == 0) {
            final avg = (sumMs / frames).toStringAsFixed(1);
            debugPrint('[Inference] 后端=$backend 第$frames帧 '
                '${ms.toStringAsFixed(1)}ms 均值${avg}ms');
          }
          final result = _postProcess(output);
          init.replyPort.send(_Reply(msg.id, result));
        } catch (e) {
          debugPrint('[Inference] 推理异常: $e');
          // 关键：异常也必须回复，否则主线程_pending永久占用，后续帧全部被跳过
          init.replyPort.send(_Error(msg.id, e.toString()));
        }
      });
    } catch (e) {
      init.replyPort.send(_InitFailed(e.toString()));
    }
  }

  static InferenceResult _postProcess(List<double> raw) {
    var sum = 0.0;
    for (final v in raw) {
      sum += v;
    }
    List<double> probs;
    if (sum > 0 && (sum - 1).abs() <= 0.05) {
      probs = List<double>.from(raw); // 已softmax
    } else {
      double maxV = double.negativeInfinity;
      for (final v in raw) {
        if (v > maxV) maxV = v;
      }
      var expSum = 0.0;
      probs = List<double>.filled(raw.length, 0);
      for (var i = 0; i < raw.length; i++) {
        probs[i] = math.exp(raw[i] - maxV);
        expSum += probs[i];
      }
      for (var i = 0; i < probs.length; i++) {
        probs[i] /= expSum;
      }
    }
    var topIdx = 0;
    for (var i = 1; i < probs.length; i++) {
      if (probs[i] > probs[topIdx]) topIdx = i;
    }
    return InferenceResult(
      topIndex: topIdx,
      topConfidence: probs[topIdx],
      probabilities: probs,
    );
  }
}

// ---------------- isolate消息载体（纯数据） ----------------

class _IsolateInit {
  final Uint8List modelBytes;
  final SendPort replyPort;
  final int inputSize;
  const _IsolateInit(this.modelBytes, this.replyPort, this.inputSize);
}

class _Ready {
  final SendPort port;
  const _Ready(this.port);
}

class _InitFailed {
  final String error;
  const _InitFailed(this.error);
}

class _Request {
  final int id;
  final FrameSnapshot snapshot;
  const _Request(this.id, this.snapshot);
}

class _Reply {
  final int id;
  final InferenceResult result;
  const _Reply(this.id, this.result);
}

class _Error {
  final int id;
  final String message;
  const _Error(this.id, this.message);
}

/// YUV420 相机帧 → RGB888，最近邻缩放到目标尺寸（纯函数）
Uint8List convertYuvToRgbResized({
  required Uint8List yPlane,
  required Uint8List uPlane,
  required Uint8List vPlane,
  required int width,
  required int height,
  required int yRowBytes,
  required int uvRowBytes,
  required int uvPixelStride,
  required int outSize,
}) {
  final out = Uint8List(outSize * outSize * 3);
  final ratioX = width / outSize;
  final ratioY = height / outSize;
  for (var oy = 0; oy < outSize; oy++) {
    var iy = (oy * ratioY).toInt();
    if (iy >= height) iy = height - 1;
    for (var ox = 0; ox < outSize; ox++) {
      var ix = (ox * ratioX).toInt();
      if (ix >= width) ix = width - 1;

      final yVal = yPlane[iy * yRowBytes + ix].toDouble();
      final uvRow = iy >> 1;
      final uvCol = ix >> 1;
      final uVal = uPlane[uvRow * uvRowBytes + uvCol * uvPixelStride];
      final vVal = vPlane[uvRow * uvRowBytes + uvCol * uvPixelStride];

      // BT.601 YUV→RGB
      var r = (yVal + 1.402 * (vVal - 128)).round();
      var g = (yVal - 0.344136 * (uVal - 128) - 0.714136 * (vVal - 128)).round();
      var b = (yVal + 1.772 * (uVal - 128)).round();

      final o = (oy * outSize + ox) * 3;
      out[o] = r < 0 ? 0 : (r > 255 ? 255 : r);
      out[o + 1] = g < 0 ? 0 : (g > 255 ? 255 : g);
      out[o + 2] = b < 0 ? 0 : (b > 255 ? 255 : b);
    }
  }
  return out;
}

/// RGBA8888 → RGB888，最近邻缩放到目标尺寸（纯函数，图传JPEG解码帧使用）
Uint8List convertRgbaToRgbResized({
  required Uint8List rgba,
  required int width,
  required int height,
  required int outSize,
}) {
  final out = Uint8List(outSize * outSize * 3);
  final ratioX = width / outSize;
  final ratioY = height / outSize;
  for (var oy = 0; oy < outSize; oy++) {
    var iy = (oy * ratioY).toInt();
    if (iy >= height) iy = height - 1;
    for (var ox = 0; ox < outSize; ox++) {
      var ix = (ox * ratioX).toInt();
      if (ix >= width) ix = width - 1;
      final src = (iy * width + ix) * 4;
      final o = (oy * outSize + ox) * 3;
      out[o] = rgba[src];
      out[o + 1] = rgba[src + 1];
      out[o + 2] = rgba[src + 2];
    }
  }
  return out;
}

/// 相机帧数据快照（纯字节数据，可跨 isolate 传递）
class FrameSnapshot {
  final Uint8List yPlane;
  final Uint8List uPlane;
  final Uint8List vPlane;
  final int width;
  final int height;
  final int yRowBytes;
  final int uvRowBytes;
  final int uvPixelStride;

  /// true 时 yPlane 存的是 RGBA8888 像素（图传JPEG解码产物），
  /// toRgbResized 走 RGBA→RGB 分支，忽略 YUV 相关字段
  final bool isRgba;

  const FrameSnapshot({
    required this.yPlane,
    required this.uPlane,
    required this.vPlane,
    required this.width,
    required this.height,
    required this.yRowBytes,
    required this.uvRowBytes,
    required this.uvPixelStride,
    this.isRgba = false,
  });

  factory FrameSnapshot.fromCameraImage(CameraImage image) {
    return FrameSnapshot(
      yPlane: Uint8List.fromList(image.planes[0].bytes),
      uPlane: Uint8List.fromList(image.planes[1].bytes),
      vPlane: Uint8List.fromList(image.planes[2].bytes),
      width: image.width,
      height: image.height,
      yRowBytes: image.planes[0].bytesPerRow,
      uvRowBytes: image.planes[1].bytesPerRow,
      uvPixelStride: image.planes[1].bytesPerPixel ?? 2,
    );
  }

  /// 图传JPEG解码后的RGBA帧快照（解码侧已缩放到目标尺寸）
  factory FrameSnapshot.fromRgba(Uint8List rgba, {required int width, required int height}) {
    return FrameSnapshot(
      yPlane: rgba,
      uPlane: Uint8List(0),
      vPlane: Uint8List(0),
      width: width,
      height: height,
      yRowBytes: width * 4,
      uvRowBytes: 0,
      uvPixelStride: 0,
      isRgba: true,
    );
  }

  /// 转换+缩放到推理输入尺寸
  Uint8List toRgbResized(int outSize) {
    if (isRgba) {
      return convertRgbaToRgbResized(
        rgba: yPlane,
        width: width,
        height: height,
        outSize: outSize,
      );
    }
    return convertYuvToRgbResized(
        yPlane: yPlane,
        uPlane: uPlane,
        vPlane: vPlane,
        width: width,
        height: height,
        yRowBytes: yRowBytes,
        uvRowBytes: uvRowBytes,
        uvPixelStride: uvPixelStride,
        outSize: outSize,
      );
  }
}
