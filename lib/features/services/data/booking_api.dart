import 'package:dio/dio.dart';

import '../../auth/data/auth_api.dart';
import '../../auth/data/auth_session.dart';
import '../../auth/data/auth_token_interceptor.dart';
import 'booking_orders.dart';
import 'pilot_roster.dart';

/// 预约接口异常，message 可直接展示给用户
class BookingException implements Exception {
  const BookingException(this.message);

  final String message;

  @override
  String toString() => message;
}

/// 飞防预约接口：订单保存在服务器，所有农户与飞手共享同一份数据
class BookingApi {
  BookingApi({Dio? dio, String? baseUrl})
    : _dio =
          dio ??
          (Dio(
            BaseOptions(
              baseUrl: _normalizeBase(baseUrl ?? defaultForumApiBase),
              connectTimeout: const Duration(seconds: 8),
              receiveTimeout: const Duration(seconds: 8),
            ),
          )..interceptors.add(
            AuthTokenInterceptor(() => AuthSession.instance.token),
          ));

  final Dio _dio;

  static String _normalizeBase(String base) =>
      base.endsWith('/') ? base.substring(0, base.length - 1) : base;

  /// 拉取全部订单（最新在前），飞手端能看到所有农户下的单
  Future<List<BookingOrder>> fetchOrders({int limit = 100}) async {
    try {
      final response = await _dio.get<Map<String, dynamic>>(
        '/api/booking/orders',
        queryParameters: {'limit': limit},
      );
      final items = response.data?['items'];
      if (items is! List) return const <BookingOrder>[];
      return items
          .whereType<Map<String, dynamic>>()
          .map(BookingOrder.fromJson)
          .toList();
    } on DioException catch (error) {
      throw BookingException(_message(error, '获取预约订单失败'));
    }
  }

  /// 农户下单
  Future<BookingOrder> create(BookingOrder order) => _sendOrder(
    () => _dio.post<Map<String, dynamic>>(
      '/api/booking/orders',
      data: order.toRequestJson(),
    ),
    '预约提交失败',
  );

  /// 农户修改自己的订单
  /// 用 PUT 而不是 PATCH：线上 Tomcat 代理基于 HttpURLConnection，不支持 PATCH 方法
  Future<BookingOrder> update(BookingOrder order) => _sendOrder(
    () => _dio.put<Map<String, dynamic>>(
      '/api/booking/orders/${order.id}',
      data: order.toRequestJson(),
    ),
    '修改预约失败',
  );

  /// 飞手接单
  Future<BookingOrder> accept(String id) => _sendOrder(
    () => _dio.post<Map<String, dynamic>>('/api/booking/orders/$id/accept'),
    '接单失败',
  );

  /// 取消接单
  Future<BookingOrder> cancel(String id) => _sendOrder(
    () => _dio.post<Map<String, dynamic>>('/api/booking/orders/$id/cancel'),
    '取消订单失败',
  );

  /// 农户删除自己的订单
  Future<void> delete(String id) async {
    try {
      await _dio.delete<Map<String, dynamic>>('/api/booking/orders/$id');
    } on DioException catch (error) {
      throw BookingException(_message(error, '删除订单失败'));
    }
  }

  /// 飞手名册：农户下单时选择飞手用
  Future<List<PilotSummary>> fetchPilots() async {
    try {
      final response = await _dio.get<Map<String, dynamic>>(
        '/api/booking/pilots',
      );
      final items = response.data?['items'];
      if (items is! List) return const <PilotSummary>[];
      return items
          .whereType<Map<String, dynamic>>()
          .map(PilotSummary.fromJson)
          .toList();
    } on DioException catch (error) {
      throw BookingException(_message(error, '获取飞手列表失败'));
    }
  }

  /// 登记为飞手（已有资料时不覆盖），带定位用于农户端按距离排序
  Future<void> registerAsPilot({double? lat, double? lng}) async {
    try {
      await _dio.post<Map<String, dynamic>>(
        '/api/booking/pilot/register',
        data: {
          if (lat != null && lng != null) 'lat': lat,
          if (lat != null && lng != null) 'lng': lng,
        },
      );
    } on DioException catch (error) {
      throw BookingException(_message(error, '飞手登记失败'));
    }
  }

  /// 我的飞手资料，未填写时返回 null
  Future<PilotProfile?> fetchMyPilotProfile() async {
    try {
      final response = await _dio.get<Map<String, dynamic>>(
        '/api/booking/pilot/profile',
      );
      final profile = response.data?['profile'];
      if (profile is! Map<String, dynamic>) return null;
      return PilotProfile.fromJson(profile);
    } on DioException catch (error) {
      throw BookingException(_message(error, '读取飞手资料失败'));
    }
  }

  /// 保存飞手资料
  Future<PilotProfile> savePilotProfile(PilotProfile profile) async {
    try {
      final response = await _dio.put<Map<String, dynamic>>(
        '/api/booking/pilot/profile',
        data: profile.toRequestJson(),
      );
      final saved = response.data?['profile'];
      if (saved is! Map<String, dynamic>) {
        throw const BookingException('保存飞手资料失败');
      }
      return PilotProfile.fromJson(saved);
    } on DioException catch (error) {
      throw BookingException(_message(error, '保存飞手资料失败'));
    }
  }

  Future<BookingOrder> _sendOrder(
    Future<Response<Map<String, dynamic>>> Function() send,
    String fallback,
  ) async {
    try {
      final response = await send();
      final order = response.data?['order'];
      if (order is! Map<String, dynamic>) {
        throw BookingException(fallback);
      }
      return BookingOrder.fromJson(order);
    } on DioException catch (error) {
      throw BookingException(_message(error, fallback));
    }
  }

  /// 优先展示服务端返回的提示，网络不通时给出通用文案
  String _message(DioException error, String fallback) {
    // 令牌过期 / 失效时服务端返回 401，直接引导重新登录
    if (error.response?.statusCode == 401) {
      return '登录已过期，请退出后重新登录';
    }
    final data = error.response?.data;
    if (data is Map && data['error'] is String) {
      return data['error'] as String;
    }
    if (error.response == null) return '网络异常，请检查网络后重试';
    return fallback;
  }
}
