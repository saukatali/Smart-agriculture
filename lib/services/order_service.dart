import '../core/network/api_client.dart';
import '../core/network/api_endpoints.dart';

class OrderService {
  static final OrderService _instance = OrderService._internal();
  factory OrderService() => _instance;
  OrderService._internal();

  /// Place order / checkout cart to MySQL
  Future<ApiResponse> checkout({
    String deliveryAddress = 'Flat 402, Shivalik Residency, Ahmedabad, Gujarat',
    String paymentMethod = 'COD',
    String customerName = 'Priya Sharma',
    String customerMobile = '+91 98765 43212',
    Map<String, dynamic>? directItem,
  }) async {
    return await ApiClient.post(
      ApiEndpoints.customerCheckout,
      body: {
        'deliveryAddress': deliveryAddress,
        'paymentMethod': paymentMethod,
        'customerName': customerName,
        'customerMobile': customerMobile,
        if (directItem != null) 'directItem': directItem,
      },
    );
  }

  /// Customer past orders with optional status filter ('all', 'active', 'delivered', 'cancelled_rejected')
  Future<ApiResponse> getCustomerOrders({String? statusFilter}) async {
    final queryParams = <String, dynamic>{};
    if (statusFilter != null && statusFilter.isNotEmpty && statusFilter != 'all') {
      queryParams['status'] = statusFilter;
    }
    return await ApiClient.get(
      ApiEndpoints.customerOrders,
      queryParams: queryParams.isNotEmpty ? queryParams : null,
    );
  }

  /// Customer single order detail with live status timeline
  Future<ApiResponse> getCustomerOrderById(int orderId) async {
    return await ApiClient.get(ApiEndpoints.customerOrderById(orderId));
  }

  /// Customer cancel a Pending order (reason optional)
  Future<ApiResponse> cancelCustomerOrder(int orderId, {String? reason}) async {
    final trimmed = reason?.trim();
    return await ApiClient.post(
      ApiEndpoints.customerOrderCancel(orderId),
      body: (trimmed != null && trimmed.isNotEmpty) ? {'reason': trimmed} : null,
    );
  }

  /// Farmer incoming orders
  Future<ApiResponse> getFarmerOrders() async {
    return await ApiClient.get(ApiEndpoints.farmerOrders);
  }

  /// Update order status
  Future<ApiResponse> updateOrderStatus(
    int orderId,
    String status, {
    String? reason,
  }) async {
    final body = <String, dynamic>{'status': status};
    final trimmed = reason?.trim();
    if (trimmed != null && trimmed.isNotEmpty) {
      body['reason'] = trimmed;
    }
    return await ApiClient.put(
      ApiEndpoints.farmerOrderStatus(orderId),
      body: body,
    );
  }
}

