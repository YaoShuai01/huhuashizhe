import 'package:dio/dio.dart';

import '../../auth/data/auth_api.dart';
import '../../auth/data/auth_session.dart';
import '../../auth/data/auth_token_interceptor.dart';
import 'booking_orders.dart';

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
    final data = error.response?.data;
    if (data is Map && data['error'] is String) {
      return data['error'] as String;
    }
    if (error.response == null) return '网络异常，请检查网络后重试';
    return fallback;
  }
}
