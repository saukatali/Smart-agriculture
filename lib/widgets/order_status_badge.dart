import 'package:flutter/material.dart';
import '../models/models.dart';
import '../theme/app_colors.dart';

class OrderStatusVisual {
  final Color background;
  final Color foreground;
  final String label;
  final IconData icon;

  const OrderStatusVisual({
    required this.background,
    required this.foreground,
    required this.label,
    required this.icon,
  });
}

OrderStatusVisual resolveOrderStatusVisual(String rawStatus) {
  switch (rawStatus.toLowerCase()) {
    case 'confirmed':
      return const OrderStatusVisual(
        background: AppColors.primarySurface,
        foreground: AppColors.primary,
        label: 'Confirmed',
        icon: Icons.verified_outlined,
      );
    case 'processing':
      return const OrderStatusVisual(
        background: Color(0xFFF3E8FF),
        foreground: Color(0xFF7C3AED),
        label: 'Processing',
        icon: Icons.inventory_2_outlined,
      );
    case 'shipped':
      return const OrderStatusVisual(
        background: Color(0xFFEFF6FF),
        foreground: Color(0xFF2563EB),
        label: 'Shipped',
        icon: Icons.local_shipping_outlined,
      );
    case 'delivered':
      return const OrderStatusVisual(
        background: AppColors.successLight,
        foreground: Color(0xFF15803D),
        label: 'Delivered',
        icon: Icons.check_circle_outline,
      );
    case 'cancelled':
      return const OrderStatusVisual(
        background: Color(0xFFFEE2E2),
        foreground: Color(0xFFDC2626),
        label: 'Cancelled',
        icon: Icons.cancel_outlined,
      );
    case 'rejected':
      return const OrderStatusVisual(
        background: Color(0xFFFFEDD5),
        foreground: Color(0xFFC2410C),
        label: 'Rejected',
        icon: Icons.block_outlined,
      );
    case 'pending':
    default:
      return const OrderStatusVisual(
        background: AppColors.badgeAmberBg,
        foreground: Color(0xFFB45309),
        label: 'Pending',
        icon: Icons.schedule_outlined,
      );
  }
}

class OrderStatusBadge extends StatelessWidget {
  final String status;

  const OrderStatusBadge({super.key, required this.status});

  @override
  Widget build(BuildContext context) {
    final visual = resolveOrderStatusVisual(status);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: visual.background,
        borderRadius: BorderRadius.circular(20),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(visual.icon, size: 13, color: visual.foreground),
          const SizedBox(width: 4),
          Text(
            visual.label,
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w700,
              color: visual.foreground,
            ),
          ),
        ],
      ),
    );
  }
}

class OrderPaymentBadge extends StatelessWidget {
  final String paymentMethod;
  final String paymentStatus;
  final String orderStatus;

  const OrderPaymentBadge({
    super.key,
    required this.paymentMethod,
    required this.paymentStatus,
    required this.orderStatus,
  });

  @override
  Widget build(BuildContext context) {
    final normalizedPay = paymentStatus.toLowerCase();
    final normalizedOrder = orderStatus.toLowerCase();
    final methodUpper = paymentMethod.toUpperCase();

    late final String label;
    late final Color bg;
    late final Color fg;

    if (normalizedPay == 'refund_pending') {
      label = 'Refund Pending';
      bg = AppColors.badgeAmberBg;
      fg = const Color(0xFFB45309);
    } else if (normalizedPay == 'refunded') {
      label = 'Refunded';
      bg = AppColors.successLight;
      fg = const Color(0xFF15803D);
    } else if ((normalizedOrder == 'cancelled' || normalizedOrder == 'rejected') &&
        normalizedPay == 'pending') {
      label = methodUpper == 'COD'
          ? 'No Refund Needed (COD)'
          : 'No Refund Needed (Unpaid)';
      bg = const Color(0xFFF1F5F9);
      fg = const Color(0xFF475569);
    } else if (normalizedPay == 'failed') {
      label = '$methodUpper Failed';
      bg = const Color(0xFFFEE2E2);
      fg = const Color(0xFFDC2626);
    } else if (normalizedPay == 'paid' || normalizedPay == 'completed') {
      label = '$methodUpper Paid';
      bg = AppColors.successLight;
      fg = const Color(0xFF15803D);
    } else {
      label = '$methodUpper Pending';
      bg = const Color(0xFFF1F5F9);
      fg = const Color(0xFF475569);
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Text(
        label,
        style: TextStyle(
          fontSize: 11,
          fontWeight: FontWeight.w600,
          color: fg,
        ),
      ),
    );
  }
}

String formatOrderCurrency(double amount) {
  if (amount == amount.roundToDouble()) {
    return '₹${amount.toStringAsFixed(0)}';
  }
  return '₹${amount.toStringAsFixed(2)}';
}

String formatOrderQuantity(double qty, String unit) {
  final formatted = qty == qty.roundToDouble()
      ? qty.toStringAsFixed(0)
      : qty.toStringAsFixed(1);
  return '$formatted $unit';
}

const List<String> _monthShortNames = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

String formatOrderDateTime(DateTime? dt) {
  if (dt == null) return '';
  final local = dt.toLocal();
  final month = _monthShortNames[local.month - 1];
  final hour12 = local.hour % 12 == 0 ? 12 : local.hour % 12;
  final minute = local.minute.toString().padLeft(2, '0');
  final period = local.hour >= 12 ? 'PM' : 'AM';
  return '${local.day} $month ${local.year}, $hour12:$minute $period';
}

String formatOrderShortDate(DateTime? dt) {
  if (dt == null) return '';
  final local = dt.toLocal();
  final month = _monthShortNames[local.month - 1];
  return '${local.day} $month ${local.year}';
}

String orderPaymentBannerText(CustomerOrder order) {
  if (order.paymentStatus == 'refund_pending') {
    return 'UPI Refund Pending: ${formatOrderCurrency(order.totalAmount)} refund is initiated and awaiting provider settlement confirmation.';
  }
  if (order.paymentStatus == 'refunded') {
    return 'Refund Completed: ${formatOrderCurrency(order.totalAmount)} has been refunded.';
  }
  if ((order.status == 'cancelled' || order.status == 'rejected') &&
      order.paymentStatus == 'pending') {
    return order.paymentMethod.toUpperCase() == 'COD'
        ? 'Payment not collected • No refund needed (COD).'
        : 'UPI payment was not captured • No refund needed.';
  }
  if (order.paymentStatus == 'failed') {
    return 'Payment failed and was not captured • No refund needed.';
  }
  return '';
}

