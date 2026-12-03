import 'dart:async';
import 'package:flutter/material.dart';
import '../models/models.dart';
import '../services/api_service.dart';
import '../theme/app_colors.dart';
import '../widgets/crop_visual_widget.dart';
import '../widgets/order_status_badge.dart';
import '../widgets/order_timeline_widget.dart';

typedef CustomerOrderDetailFetcher = Future<ApiResponse> Function(int orderId);
typedef CustomerOrderCancelAction = Future<ApiResponse> Function(
  int orderId, {
  String? reason,
});

class CustomerOrderDetailScreen extends StatefulWidget {
  final int orderId;
  final CustomerOrder? initialOrder;
  final CustomerOrderDetailFetcher? fetchOrderDetail;
  final CustomerOrderCancelAction? cancelOrderAction;
  final Duration pollInterval;

  const CustomerOrderDetailScreen({
    super.key,
    required this.orderId,
    this.initialOrder,
    this.fetchOrderDetail,
    this.cancelOrderAction,
    this.pollInterval = const Duration(seconds: 15),
  });

  @override
  State<CustomerOrderDetailScreen> createState() =>
      _CustomerOrderDetailScreenState();
}

class _CustomerOrderDetailScreenState extends State<CustomerOrderDetailScreen>
    with WidgetsBindingObserver {
  CustomerOrder? _order;
  bool _isLoading = true;
  bool _isRefreshing = false;
  bool _isCancelling = false;
  bool _hasTransientSyncError = false;
  String? _errorMessage;

  Timer? _pollTimer;
  bool _isLifecycleActive = true;
  bool _isModalPaused = false;
  bool _isCoveredByRoute = false;
  ModalRoute<dynamic>? _observedRoute;
  Animation<double>? _observedSecondaryAnimation;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _order = widget.initialOrder;
    _isLoading = _order == null;
    _syncPollingTimer();
    _loadOrder(silent: _order != null);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final route = ModalRoute.of(context);
    if (route != _observedRoute) {
      _observedSecondaryAnimation?.removeListener(_handleRouteOverlayChanged);
      _observedRoute = route;
      _observedSecondaryAnimation = route?.secondaryAnimation;
      _observedSecondaryAnimation?.addListener(_handleRouteOverlayChanged);
      _handleRouteOverlayChanged();
    }
  }

  @override
  void dispose() {
    _cancelPollingTimer();
    _observedSecondaryAnimation?.removeListener(_handleRouteOverlayChanged);
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final bool shouldActivate = state == AppLifecycleState.resumed;
    if (_isLifecycleActive == shouldActivate) return;
    _isLifecycleActive = shouldActivate;
    if (!shouldActivate) {
      _cancelPollingTimer();
      if (mounted) setState(() {});
      return;
    }
    _syncPollingTimer();
    if (_shouldPoll) {
      _loadOrder(silent: true);
    }
  }

  void _handleRouteOverlayChanged() {
    final status = _observedSecondaryAnimation?.status;
    final bool covered =
        status != null && status != AnimationStatus.dismissed;
    if (_isCoveredByRoute == covered) return;
    _isCoveredByRoute = covered;
    if (covered) {
      _cancelPollingTimer();
      if (mounted) setState(() {});
    } else {
      _syncPollingTimer();
      if (mounted) setState(() {});
      if (_shouldPoll) {
        _loadOrder(silent: true);
      }
    }
  }

  bool get _shouldPoll {
    return mounted &&
        _order != null &&
        _order!.isActive &&
        _isLifecycleActive &&
        !_isModalPaused &&
        !_isCoveredByRoute;
  }

  void _cancelPollingTimer() {
    _pollTimer?.cancel();
    _pollTimer = null;
  }

  void _syncPollingTimer() {
    if (!_shouldPoll) {
      _cancelPollingTimer();
      return;
    }
    if (_pollTimer != null && _pollTimer!.isActive) return;
    _pollTimer = Timer.periodic(widget.pollInterval, (_) {
      if (_shouldPoll && !_isRefreshing) {
        _loadOrder(silent: true);
      }
    });
  }

  Future<void> _loadOrder({bool silent = false}) async {
    if (_isRefreshing) return;
    _isRefreshing = true;
    if (!silent && mounted) {
      setState(() {
        _isLoading = true;
        _errorMessage = null;
      });
    }

    try {
      final fetcher =
          widget.fetchOrderDetail ?? ApiService().getCustomerOrderById;
      final res = await fetcher(widget.orderId);
      if (!mounted) return;

      if (res.success && res.data is Map) {
        final dataMap = Map<String, dynamic>.from(res.data as Map);
        final dynamic rawOrder = dataMap['order'] ?? dataMap;
        if (rawOrder is Map) {
          final parsed = CustomerOrder.fromJson(
            Map<String, dynamic>.from(rawOrder),
          );
          setState(() {
            _order = parsed;
            _isLoading = false;
            _hasTransientSyncError = false;
            _errorMessage = null;
          });
          _syncPollingTimer();
          return;
        }
      }

      setState(() {
        _isLoading = false;
        if (_order == null) {
          _errorMessage = res.message.isNotEmpty
              ? res.message
              : 'Unable to load order details.';
        } else {
          _hasTransientSyncError = true;
        }
      });
      _syncPollingTimer();
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _isLoading = false;
        if (_order == null) {
          _errorMessage = 'Unable to connect right now. Please try again.';
        } else {
          _hasTransientSyncError = true;
        }
      });
      _syncPollingTimer();
    } finally {
      _isRefreshing = false;
    }
  }

  Future<void> _promptCancelOrder() async {
    final currentOrder = _order;
    if (currentOrder == null || !currentOrder.canCustomerCancel || _isCancelling) {
      return;
    }

    _isModalPaused = true;
    _cancelPollingTimer();
    String reasonText = '';

    try {
      final bool isPaidUpi =
          currentOrder.paymentMethod.toUpperCase() == 'UPI' &&
          (currentOrder.paymentStatus == 'paid' ||
              currentOrder.paymentStatus == 'completed');

      final bool? confirmed = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
          ),
          title: const Text(
            'Cancel This Order?',
            style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700),
          ),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Order ${currentOrder.orderNumber} will be cancelled immediately because the farmer has not confirmed it yet.',
                style: const TextStyle(fontSize: 13, color: Color(0xFF475569)),
              ),
              const SizedBox(height: 10),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: isPaidUpi
                      ? AppColors.badgeAmberBg
                      : const Color(0xFFF8FAFC),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Text(
                  isPaidUpi
                      ? 'Your UPI payment will be marked Refund Pending while refund settlement is verified.'
                      : (currentOrder.paymentMethod.toUpperCase() == 'COD'
                          ? 'Cash on Delivery: no refund transaction is required.'
                          : 'Payment has not been captured yet; no refund transaction is required.'),
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w500,
                    color: isPaidUpi
                        ? const Color(0xFFB45309)
                        : const Color(0xFF475569),
                  ),
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                maxLines: 2,
                decoration: InputDecoration(
                  labelText: 'Reason (optional)',
                  hintText: 'Changed delivery plans...',
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(10),
                  ),
                  contentPadding: const EdgeInsets.symmetric(
                    horizontal: 12,
                    vertical: 10,
                  ),
                ),
                onChanged: (value) => reasonText = value,
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('Keep Order'),
            ),
            ElevatedButton(
              onPressed: () => Navigator.pop(ctx, true),
              style: ElevatedButton.styleFrom(
                backgroundColor: const Color(0xFFDC2626),
                foregroundColor: Colors.white,
              ),
              child: const Text('Confirm Cancel'),
            ),
          ],
        ),
      );

      if (confirmed == true && mounted) {
        await _executeCustomerCancel(currentOrder, reasonText);
      }
    } finally {
      _isModalPaused = false;
      _syncPollingTimer();
    }
  }

  Future<void> _executeCustomerCancel(
    CustomerOrder currentOrder,
    String reasonText,
  ) async {
    setState(() => _isCancelling = true);
    try {
      final action =
          widget.cancelOrderAction ?? ApiService().cancelCustomerOrder;
      final res = await action(
        currentOrder.id,
        reason: reasonText.trim().isNotEmpty ? reasonText.trim() : null,
      );
      if (!mounted) return;

      if (res.success) {
        CustomerOrder? updated;
        if (res.data is Map && res.data['order'] is Map) {
          updated = CustomerOrder.fromJson(
            Map<String, dynamic>.from(res.data['order'] as Map),
          );
        }
        setState(() {
          if (updated != null) _order = updated;
          _isCancelling = false;
        });
        _syncPollingTimer();
        if (updated == null) {
          await _loadOrder(silent: true);
        }
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text(
                res.message.isNotEmpty
                    ? res.message
                    : 'Order cancelled successfully.',
              ),
              backgroundColor: AppColors.primary,
            ),
          );
        }
      } else {
        setState(() => _isCancelling = false);
        await _loadOrder(silent: true);
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text(
                res.message.isNotEmpty
                    ? res.message
                    : 'Could not cancel this order.',
              ),
              backgroundColor: const Color(0xFFDC2626),
            ),
          );
        }
      }
    } catch (_) {
      if (!mounted) return;
      setState(() => _isCancelling = false);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Network error while cancelling order.'),
          backgroundColor: Color(0xFFDC2626),
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final order = _order;

    return Scaffold(
      backgroundColor: const Color(0xFFF8FAFC),
      appBar: AppBar(
        backgroundColor: Colors.white,
        surfaceTintColor: Colors.white,
        elevation: 0,
        leading: IconButton(
          icon: const Icon(Icons.arrow_back_ios_new, size: 18),
          onPressed: () => Navigator.pop(context),
        ),
        title: const Text(
          'Order Tracking',
          style: TextStyle(
            fontSize: 17,
            fontWeight: FontWeight.w700,
            color: Color(0xFF0F172A),
          ),
        ),
        actions: [
          if (order != null)
            Padding(
              padding: const EdgeInsets.only(right: 12),
              child: Center(child: _buildLiveStatusChip(order)),
            ),
        ],
      ),
      body: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 440),
          child: _buildBody(order),
        ),
      ),
    );
  }

  Widget _buildLiveStatusChip(CustomerOrder order) {
    final bool liveActive = order.isActive &&
        _isLifecycleActive &&
        !_isModalPaused &&
        !_isCoveredByRoute;
    if (order.isTerminal) {
      return OrderStatusBadge(status: order.status);
    }
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: liveActive ? AppColors.primarySurface : const Color(0xFFF1F5F9),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            liveActive ? Icons.sensors_rounded : Icons.pause_circle_outline,
            size: 13,
            color: liveActive ? AppColors.primary : const Color(0xFF64748B),
          ),
          const SizedBox(width: 4),
          Text(
            liveActive ? 'Live • 15s' : 'Paused',
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w700,
              color: liveActive ? AppColors.primary : const Color(0xFF64748B),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildBody(CustomerOrder? order) {
    if (_isLoading && order == null) {
      return const Center(child: CircularProgressIndicator());
    }

    if (order == null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(
                Icons.receipt_long_outlined,
                size: 46,
                color: Color(0xFF94A3B8),
              ),
              const SizedBox(height: 12),
              Text(
                _errorMessage ?? 'Order details unavailable.',
                textAlign: TextAlign.center,
                style: const TextStyle(
                  fontSize: 14,
                  color: Color(0xFF475569),
                ),
              ),
              const SizedBox(height: 14),
              ElevatedButton(
                onPressed: () => _loadOrder(silent: false),
                style: ElevatedButton.styleFrom(
                  backgroundColor: AppColors.primary,
                  foregroundColor: Colors.white,
                ),
                child: const Text('Retry'),
              ),
            ],
          ),
        ),
      );
    }

    final bannerText = orderPaymentBannerText(order);

    return RefreshIndicator(
      onRefresh: () => _loadOrder(silent: true),
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 28),
        children: [
          if (_hasTransientSyncError)
            Container(
              margin: const EdgeInsets.only(bottom: 12),
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              decoration: BoxDecoration(
                color: AppColors.badgeAmberBg,
                borderRadius: BorderRadius.circular(10),
              ),
              child: const Row(
                children: [
                  Icon(Icons.wifi_off_rounded, size: 15, color: Color(0xFFB45309)),
                  SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      'Sync delayed. Pull down to refresh order status.',
                      style: TextStyle(fontSize: 12, color: Color(0xFFB45309)),
                    ),
                  ),
                ],
              ),
            ),
          _buildHeaderCard(order),
          if (bannerText.isNotEmpty ||
              (order.cancellationReason != null &&
                  order.cancellationReason!.trim().isNotEmpty)) ...[
            const SizedBox(height: 12),
            _buildRefundAndReasonBanner(order, bannerText),
          ],
          const SizedBox(height: 12),
          _buildSectionCard(
            title: 'Fulfillment Timeline',
            child: OrderTimelineWidget(
              steps: order.timeline,
              currentStatus: order.status,
            ),
          ),
          const SizedBox(height: 12),
          _buildSectionCard(
            title: 'Items Ordered (${order.items.length})',
            child: _buildItemsBreakdown(order),
          ),
          const SizedBox(height: 12),
          _buildSectionCard(
            title: 'Delivery & Payment Summary',
            child: _buildSummaryRows(order),
          ),
          if (order.canCustomerCancel) ...[
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: OutlinedButton.icon(
                onPressed: _isCancelling ? null : _promptCancelOrder,
                icon: _isCancelling
                    ? const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.cancel_outlined, size: 18),
                label: Text(_isCancelling ? 'Cancelling...' : 'Cancel Order'),
                style: OutlinedButton.styleFrom(
                  foregroundColor: const Color(0xFFDC2626),
                  side: const BorderSide(color: Color(0xFFFCA5A5)),
                  padding: const EdgeInsets.symmetric(vertical: 14),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12),
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildHeaderCard(CustomerOrder order) {
    final placedStr = formatOrderDateTime(order.createdAt);
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: const Color(0xFFE2E8F0)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  order.orderNumber,
                  style: const TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.w800,
                    color: Color(0xFF0F172A),
                  ),
                ),
              ),
              OrderStatusBadge(status: order.status),
            ],
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              OrderPaymentBadge(
                paymentMethod: order.paymentMethod,
                paymentStatus: order.paymentStatus,
                orderStatus: order.status,
              ),
              if (placedStr.isNotEmpty)
                Text(
                  'Placed $placedStr',
                  style: const TextStyle(
                    fontSize: 12,
                    color: Color(0xFF64748B),
                  ),
                ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            'Sold by ${order.farmerName}',
            style: const TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w600,
              color: Color(0xFF334155),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildRefundAndReasonBanner(CustomerOrder order, String bannerText) {
    final bool isRefundPending = order.paymentStatus == 'refund_pending';
    final bool isRefunded = order.paymentStatus == 'refunded';
    final Color bg = isRefundPending
        ? AppColors.badgeAmberBg
        : (isRefunded ? AppColors.successLight : const Color(0xFFF1F5F9));
    final Color fg = isRefundPending
        ? const Color(0xFFB45309)
        : (isRefunded ? const Color(0xFF15803D) : const Color(0xFF334155));

    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(14),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (bannerText.isNotEmpty)
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(
                  isRefunded
                      ? Icons.check_circle_outline
                      : (isRefundPending
                          ? Icons.currency_rupee_rounded
                          : Icons.info_outline),
                  size: 18,
                  color: fg,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    bannerText,
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w600,
                      color: fg,
                    ),
                  ),
                ),
              ],
            ),
          if (order.cancellationReason != null &&
              order.cancellationReason!.trim().isNotEmpty) ...[
            if (bannerText.isNotEmpty) const SizedBox(height: 8),
            Text(
              'Reason: ${order.cancellationReason!.trim()}',
              style: TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w500,
                color: fg,
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildSectionCard({required String title, required Widget child}) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: const Color(0xFFE2E8F0)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: const TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w700,
              color: Color(0xFF0F172A),
            ),
          ),
          const SizedBox(height: 12),
          child,
        ],
      ),
    );
  }

  Widget _buildItemsBreakdown(CustomerOrder order) {
    if (order.items.isEmpty) {
      return const Text(
        'Order item breakdown unavailable for this order.',
        style: TextStyle(fontSize: 13, color: Color(0xFF64748B)),
      );
    }

    return Column(
      children: [
        ...order.items.map((item) {
          return Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                CropVisualWidget(
                  cropType: item.primaryImage ?? 'grain',
                  productName: item.productName,
                  width: 44,
                  height: 44,
                  borderRadius: 10,
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        item.productName,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                          color: Color(0xFF0F172A),
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        '${formatOrderQuantity(item.quantity, item.unit)} • ${formatOrderCurrency(item.unitPrice)}/${item.unit}',
                        style: const TextStyle(
                          fontSize: 12,
                          color: Color(0xFF64748B),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(width: 8),
                Text(
                  formatOrderCurrency(item.subtotal),
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                    color: Color(0xFF0F172A),
                  ),
                ),
              ],
            ),
          );
        }),
        const Divider(height: 16),
        Row(
          children: [
            const Expanded(
              child: Text(
                'Order Total',
                style: TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w700,
                  color: Color(0xFF0F172A),
                ),
              ),
            ),
            Text(
              formatOrderCurrency(order.totalAmount),
              style: const TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.w800,
                color: AppColors.primary,
              ),
            ),
          ],
        ),
      ],
    );
  }

  Widget _buildSummaryRows(CustomerOrder order) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _summaryRow('Delivery Address', order.deliveryAddress.isEmpty ? 'Default saved address' : order.deliveryAddress),
        const SizedBox(height: 8),
        _summaryRow('Payment Method', order.paymentMethod.toUpperCase()),
        const SizedBox(height: 8),
        _summaryRow('Payment Status', order.refundStatusLabel),
      ],
    );
  }

  Widget _summaryRow(String label, String value) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(
          width: 118,
          child: Text(
            label,
            style: const TextStyle(fontSize: 12, color: Color(0xFF64748B)),
          ),
        ),
        Expanded(
          child: Text(
            value,
            style: const TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w600,
              color: Color(0xFF0F172A),
            ),
          ),
        ),
      ],
    );
  }
}
