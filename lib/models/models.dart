import 'package:flutter/material.dart';

double _parseOrderDouble(dynamic value, [double fallback = 0.0]) {
  if (value is num) return value.toDouble();
  if (value is String) return double.tryParse(value) ?? fallback;
  return fallback;
}

int _parseOrderInt(dynamic value, [int fallback = 0]) {
  if (value is int) return value;
  if (value is num) return value.toInt();
  if (value is String) return int.tryParse(value) ?? fallback;
  return fallback;
}

DateTime? _parseOrderDate(dynamic value) {
  if (value == null) return null;
  if (value is DateTime) return value;
  final raw = value.toString().trim();
  if (raw.isEmpty) return null;
  return DateTime.tryParse(raw);
}

class CustomerOrderItem {
  final int id;
  final int? productId;
  final String productName;
  final double quantity;
  final String unit;
  final double unitPrice;
  final double subtotal;
  final String? primaryImage;

  const CustomerOrderItem({
    required this.id,
    this.productId,
    required this.productName,
    required this.quantity,
    this.unit = 'kg',
    required this.unitPrice,
    required this.subtotal,
    this.primaryImage,
  });

  factory CustomerOrderItem.fromJson(Map<String, dynamic> json) {
    final qty = _parseOrderDouble(json['quantity'], 1.0);
    final unitPrice = _parseOrderDouble(json['unitPrice'] ?? json['price']);
    final subtotal = _parseOrderDouble(
      json['subtotal'] ?? json['total'],
      qty * unitPrice,
    );
    return CustomerOrderItem(
      id: _parseOrderInt(json['id']),
      productId: json['productId'] != null ? _parseOrderInt(json['productId']) : null,
      productName: (json['productName'] ?? json['name'] ?? 'Produce').toString(),
      quantity: qty,
      unit: (json['unit'] ?? 'kg').toString(),
      unitPrice: unitPrice,
      subtotal: subtotal,
      primaryImage: json['primaryImage']?.toString(),
    );
  }
}

class OrderTimelineStep {
  final String status;
  final String label;
  final String description;
  final String state;
  final DateTime? timestamp;
  final String? note;

  const OrderTimelineStep({
    required this.status,
    required this.label,
    required this.description,
    required this.state,
    this.timestamp,
    this.note,
  });

  bool get isCompleted => state == 'completed';
  bool get isCurrent => state == 'current';
  bool get isUpcoming => state == 'upcoming';
  bool get isTerminated => state == 'terminated';

  factory OrderTimelineStep.fromJson(Map<String, dynamic> json) {
    return OrderTimelineStep(
      status: (json['status'] ?? 'pending').toString().toLowerCase(),
      label: (json['label'] ?? 'Order Placed').toString(),
      description: (json['description'] ?? '').toString(),
      state: (json['state'] ?? 'upcoming').toString().toLowerCase(),
      timestamp: _parseOrderDate(json['timestamp']),
      note: json['note']?.toString(),
    );
  }
}

class CustomerOrder {
  final int id;
  final String orderNumber;
  final int customerId;
  final int? farmerId;
  final String farmerName;
  final double totalAmount;
  final String status;
  final String deliveryAddress;
  final String paymentMethod;
  final String paymentStatus;
  final String? cancellationReason;
  final String? customerName;
  final String? customerMobile;
  final DateTime? createdAt;
  final DateTime? updatedAt;
  final List<CustomerOrderItem> items;
  final List<OrderTimelineStep> timeline;

  const CustomerOrder({
    required this.id,
    required this.orderNumber,
    required this.customerId,
    this.farmerId,
    this.farmerName = 'AgriSmart Farmer',
    required this.totalAmount,
    required this.status,
    required this.deliveryAddress,
    this.paymentMethod = 'COD',
    this.paymentStatus = 'pending',
    this.cancellationReason,
    this.customerName,
    this.customerMobile,
    this.createdAt,
    this.updatedAt,
    this.items = const [],
    this.timeline = const [],
  });

  bool get isTerminal =>
      status == 'delivered' || status == 'cancelled' || status == 'rejected';

  bool get isActive => !isTerminal;

  bool get canCustomerCancel => status == 'pending';

  bool get canAdminCancel =>
      status == 'pending' || status == 'confirmed' || status == 'processing';

  String get statusLabel {
    switch (status) {
      case 'pending':
        return 'Pending';
      case 'confirmed':
        return 'Confirmed';
      case 'processing':
        return 'Processing';
      case 'shipped':
        return 'Shipped';
      case 'delivered':
        return 'Delivered';
      case 'cancelled':
        return 'Cancelled';
      case 'rejected':
        return 'Rejected';
      default:
        if (status.isEmpty) return 'Pending';
        return status[0].toUpperCase() + status.substring(1);
    }
  }

  String get refundStatusLabel {
    if (paymentStatus == 'refund_pending') {
      return 'Refund Pending';
    }
    if (paymentStatus == 'refunded') {
      return 'Refunded';
    }
    if ((status == 'cancelled' || status == 'rejected') &&
        paymentStatus == 'pending') {
      return paymentMethod.toUpperCase() == 'COD'
          ? 'No Refund Needed (COD)'
          : 'No Refund Needed (Unpaid)';
    }
    if (paymentStatus == 'failed') {
      return 'Payment Failed';
    }
    if (paymentStatus == 'paid' || paymentStatus == 'completed') {
      return 'Paid';
    }
    return 'Payment Pending';
  }

  factory CustomerOrder.fromJson(Map<String, dynamic> json) {
    final rawItems = json['items'];
    final parsedItems = rawItems is List
        ? rawItems
            .whereType<Map>()
            .map((e) => CustomerOrderItem.fromJson(Map<String, dynamic>.from(e)))
            .toList()
        : <CustomerOrderItem>[];

    final rawTimeline = json['timeline'];
    final parsedTimeline = rawTimeline is List
        ? rawTimeline
            .whereType<Map>()
            .map((e) => OrderTimelineStep.fromJson(Map<String, dynamic>.from(e)))
            .toList()
        : <OrderTimelineStep>[];

    return CustomerOrder(
      id: _parseOrderInt(json['id']),
      orderNumber: (json['orderNumber'] ?? '').toString(),
      customerId: _parseOrderInt(json['customerId']),
      farmerId: json['farmerId'] != null ? _parseOrderInt(json['farmerId']) : null,
      farmerName: (json['farmerName'] ?? 'AgriSmart Farmer').toString(),
      totalAmount: _parseOrderDouble(json['totalAmount']),
      status: (json['status'] ?? 'pending').toString().toLowerCase(),
      deliveryAddress: (json['deliveryAddress'] ?? '').toString(),
      paymentMethod: (json['paymentMethod'] ?? 'COD').toString(),
      paymentStatus: (json['paymentStatus'] ?? 'pending').toString().toLowerCase(),
      cancellationReason: json['cancellationReason']?.toString(),
      customerName: json['customerName']?.toString(),
      customerMobile: json['customerMobile']?.toString(),
      createdAt: _parseOrderDate(json['createdAt']),
      updatedAt: _parseOrderDate(json['updatedAt']),
      items: parsedItems,
      timeline: parsedTimeline,
    );
  }
}

enum AppRole {
  farmer,
  customer,
  admin,
}

class RoleOption {
  final AppRole role;
  final String title;
  final String description;
  final List<String> tags;
  final IconData icon;
  final Color iconBgColor;
  final Color iconColor;

  const RoleOption({
    required this.role,
    required this.title,
    required this.description,
    required this.tags,
    required this.icon,
    required this.iconBgColor,
    required this.iconColor,
  });
}

class TrendingCropItem {
  final String title;
  final String badgeText;
  final String subBadgeText;
  final String priceInfo;
  final String imageType;

  const TrendingCropItem({
    required this.title,
    required this.badgeText,
    required this.subBadgeText,
    required this.priceInfo,
    required this.imageType,
  });
}

class CategoryItem {
  final String label;
  final IconData icon;
  final Color bgColor;

  const CategoryItem({
    required this.label,
    required this.icon,
    required this.bgColor,
  });
}

class CatalogProduct {
  final String name;
  final String farmer;
  final String price;
  final String badge;
  final Color badgeColor;
  final Color badgeTextColor;
  final String imageType;

  const CatalogProduct({
    required this.name,
    required this.farmer,
    required this.price,
    required this.badge,
    required this.badgeColor,
    required this.badgeTextColor,
    required this.imageType,
  });
}

class FarmerProfile {
  final String name;
  final String initials;
  final double rating;
  final int reviewsCount;
  final String distance;

  const FarmerProfile({
    required this.name,
    required this.initials,
    required this.rating,
    required this.reviewsCount,
    required this.distance,
  });
}

class SmartRecommendation {
  final String title;
  final String confidence;
  final String description;
  final String profitIncrease;
  final String actionLabel;
  final IconData icon;

  const SmartRecommendation({
    required this.title,
    required this.confidence,
    required this.description,
    required this.profitIncrease,
    required this.actionLabel,
    required this.icon,
  });
}

class HighDemandCrop {
  final String name;
  final String tag;
  final bool isHighDemand;
  final String projectedPrice;
  final String imageType;

  const HighDemandCrop({
    required this.name,
    required this.tag,
    required this.isHighDemand,
    required this.projectedPrice,
    required this.imageType,
  });
}

class AdminMetric {
  final String title;
  final String value;
  final String subtext;
  final IconData icon;
  final bool isPositive;

  const AdminMetric({
    required this.title,
    required this.value,
    required this.subtext,
    required this.icon,
    this.isPositive = true,
  });
}
