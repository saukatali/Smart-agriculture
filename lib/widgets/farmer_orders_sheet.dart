import 'package:flutter/material.dart';
import '../models/models.dart';
import '../services/api_service.dart';
import '../theme/app_colors.dart';
import 'order_status_badge.dart';

typedef SheetOrdersFetcher = Future<ApiResponse> Function();
typedef SheetOrderStatusUpdater = Future<ApiResponse> Function(
  int orderId,
  String status, {
  String? reason,
});
typedef SheetAdminCancelAction = Future<ApiResponse> Function(
  int orderId,
  String reason,
);
typedef SheetRefundConfirmAction = Future<ApiResponse> Function(
  int orderId,
  String providerRefundId, {
  String? note,
});

class FarmerOrdersSheet extends StatefulWidget {
  final VoidCallback? onOrdersUpdated;
  final bool? isAdmin;
  final SheetOrdersFetcher? ordersFetcher;
  final SheetOrderStatusUpdater? statusUpdater;
  final SheetAdminCancelAction? adminCancelAction;
  final SheetRefundConfirmAction? refundConfirmAction;

  const FarmerOrdersSheet({
    super.key,
    this.onOrdersUpdated,
    this.isAdmin,
    this.ordersFetcher,
    this.statusUpdater,
    this.adminCancelAction,
    this.refundConfirmAction,
  });

  static void show(
    BuildContext context, {
    VoidCallback? onOrdersUpdated,
    bool? isAdmin,
  }) {
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (context) => FarmerOrdersSheet(
        onOrdersUpdated: onOrdersUpdated,
        isAdmin: isAdmin,
      ),
    );
  }

  @override
  State<FarmerOrdersSheet> createState() => _FarmerOrdersSheetState();
}

class _FarmerOrdersSheetState extends State<FarmerOrdersSheet> {
  bool _isLoading = true;
  List<dynamic> _orders = [];
  String? _errorMessage;
  String? _feedbackMessage;
  bool _feedbackIsError = false;

  @override
  void initState() {
    super.initState();
    _loadOrders();
  }

  bool get _isAdminView =>
      widget.isAdmin ?? (AuthService().currentRole == AppRole.admin);

  int? _parseOrderId(dynamic raw) {
    if (raw is int) return raw;
    if (raw is num) return raw.toInt();
    return int.tryParse(raw?.toString() ?? '');
  }

  void _setFeedback(String message, {bool isError = false}) {
    setState(() {
      _feedbackMessage = message;
      _feedbackIsError = isError;
    });
  }

  Future<void> _loadOrders() async {
    setState(() {
      _isLoading = true;
      _errorMessage = null;
    });
    try {
      final res = widget.ordersFetcher != null
          ? await widget.ordersFetcher!()
          : (_isAdminView
              ? await ApiService().getAllOrders()
              : await ApiService().getFarmerOrders());
      if (!mounted) return;
      if (res.success && res.data is Map && res.data['orders'] is List) {
        setState(() {
          _orders = List<dynamic>.from(res.data['orders'] as List<dynamic>);
          _isLoading = false;
          _errorMessage = null;
        });
        return;
      }

      final errText = res.message.isNotEmpty
          ? res.message
          : 'Unable to load orders right now.';
      setState(() {
        _isLoading = false;
        _errorMessage = errText;
        if (_orders.isNotEmpty) {
          _feedbackMessage = errText;
          _feedbackIsError = true;
        }
      });
    } catch (_) {
      if (!mounted) return;
      const errText = 'Network error while loading orders. Please try again.';
      setState(() {
        _isLoading = false;
        _errorMessage = errText;
        if (_orders.isNotEmpty) {
          _feedbackMessage = errText;
          _feedbackIsError = true;
        }
      });
    }
  }

  Future<void> _updateStatus(
    int orderId,
    String newStatus, {
    String? reason,
  }) async {
    try {
      final updater = widget.statusUpdater ?? ApiService().updateOrderStatus;
      final res = await updater(orderId, newStatus, reason: reason);
      if (!mounted) return;
      if (res.success) {
        final updatedOrder = (res.data is Map && res.data['order'] is Map)
            ? Map<String, dynamic>.from(res.data['order'] as Map)
            : null;
        setState(() {
          final idx = _orders.indexWhere((o) => _parseOrderId(o['id']) == orderId);
          if (idx >= 0) {
            final current = Map<String, dynamic>.from(_orders[idx] as Map);
            current['status'] = updatedOrder?['status'] ?? newStatus;
            if (updatedOrder != null) {
              if (updatedOrder.containsKey('paymentStatus')) {
                current['paymentStatus'] = updatedOrder['paymentStatus'];
              }
              if (updatedOrder.containsKey('cancellationReason')) {
                current['cancellationReason'] =
                    updatedOrder['cancellationReason'];
              }
            } else if (reason != null && reason.trim().isNotEmpty) {
              current['cancellationReason'] = reason.trim();
            }
            _orders[idx] = current;
          }
          _feedbackMessage = res.message.isNotEmpty
              ? res.message
              : 'Order status updated to ${newStatus.toUpperCase()}!';
          _feedbackIsError = false;
        });
        widget.onOrdersUpdated?.call();
      } else {
        _setFeedback(
          res.message.isNotEmpty
              ? res.message
              : 'Could not update order status.',
          isError: true,
        );
      }
    } catch (e) {
      if (mounted) {
        _setFeedback('Failed: $e', isError: true);
      }
    }
  }

  Future<void> _promptAdminCancel(int orderId, String orderNumber) async {
    String reasonText = '';
    String? validationError;

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
          title: const Text(
            'Admin Cancel Order',
            style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
          ),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Provide a mandatory reason to cancel $orderNumber.',
                style: const TextStyle(fontSize: 13, color: Color(0xFF475569)),
              ),
              const SizedBox(height: 12),
              TextField(
                maxLines: 2,
                decoration: InputDecoration(
                  labelText: 'Cancellation reason *',
                  hintText: 'Farmer reported flood damage...',
                  errorText: validationError,
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(10),
                  ),
                ),
                onChanged: (value) {
                  reasonText = value;
                  if (validationError != null) {
                    setDialogState(() => validationError = null);
                  }
                },
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('Dismiss'),
            ),
            ElevatedButton(
              onPressed: () {
                if (reasonText.trim().length < 3) {
                  setDialogState(
                    () => validationError =
                        'Enter at least 3 non-whitespace characters.',
                  );
                  return;
                }
                Navigator.pop(ctx, true);
              },
              style: ElevatedButton.styleFrom(
                backgroundColor: const Color(0xFFDC2626),
                foregroundColor: Colors.white,
              ),
              child: const Text('Confirm Cancel'),
            ),
          ],
        ),
      ),
    );

    if (confirmed != true || !mounted) return;
    try {
      final cancelFn = widget.adminCancelAction ?? ApiService().cancelAdminOrder;
      final res = await cancelFn(orderId, reasonText.trim());
      if (!mounted) return;
      if (res.success) {
        final updatedOrder = (res.data is Map && res.data['order'] is Map)
            ? Map<String, dynamic>.from(res.data['order'] as Map)
            : null;
        setState(() {
          final idx = _orders.indexWhere((o) => _parseOrderId(o['id']) == orderId);
          if (idx >= 0) {
            final current = Map<String, dynamic>.from(_orders[idx] as Map);
            current['status'] = updatedOrder?['status'] ?? 'cancelled';
            current['paymentStatus'] =
                updatedOrder?['paymentStatus'] ?? current['paymentStatus'];
            current['cancellationReason'] =
                updatedOrder?['cancellationReason'] ?? reasonText.trim();
            _orders[idx] = current;
          }
          _feedbackMessage = res.message.isNotEmpty
              ? res.message
              : 'Order cancelled by Admin.';
          _feedbackIsError = false;
        });
        widget.onOrdersUpdated?.call();
      } else {
        _setFeedback(
          res.message.isNotEmpty
              ? res.message
              : 'Failed to cancel order.',
          isError: true,
        );
      }
    } catch (e) {
      if (mounted) {
        _setFeedback('Failed: $e', isError: true);
      }
    }
  }

  Future<void> _promptConfirmRefund(int orderId, String orderNumber) async {
    String refundIdText = '';
    String noteText = '';
    String? validationError;

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
          title: const Text(
            'Log UPI Refund Reference',
            style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
          ),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'Record a payment provider refund reference for $orderNumber. Orders remain Refund Pending until verified via live payment gateway or signed provider webhook.',
                style: const TextStyle(fontSize: 12.5, color: Color(0xFF475569)),
              ),
              const SizedBox(height: 12),
              TextField(
                decoration: InputDecoration(
                  labelText: 'Provider Refund ID *',
                  hintText: 'rfnd_9876543210',
                  errorText: validationError,
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(10),
                  ),
                ),
                onChanged: (value) {
                  refundIdText = value;
                  if (validationError != null) {
                    setDialogState(() => validationError = null);
                  }
                },
              ),
              const SizedBox(height: 10),
              TextField(
                decoration: InputDecoration(
                  labelText: 'Settlement note (optional)',
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(10),
                  ),
                ),
                onChanged: (value) => noteText = value,
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx, false),
              child: const Text('Cancel'),
            ),
            ElevatedButton(
              onPressed: () {
                if (refundIdText.trim().length < 3) {
                  setDialogState(
                    () => validationError =
                        'Enter a valid provider refund ID (min 3 chars).',
                  );
                  return;
                }
                Navigator.pop(ctx, true);
              },
              style: ElevatedButton.styleFrom(
                backgroundColor: AppColors.primary,
                foregroundColor: Colors.white,
              ),
              child: const Text('Mark Refunded'),
            ),
          ],
        ),
      ),
    );

    if (confirmed != true || !mounted) return;
    try {
      final confirmFn =
          widget.refundConfirmAction ?? ApiService().confirmOrderRefund;
      final res = await confirmFn(
        orderId,
        refundIdText.trim(),
        note: noteText.trim().isNotEmpty ? noteText.trim() : null,
      );
      if (!mounted) return;
      if (res.success &&
          res.data is Map &&
          (res.data['order']?['paymentStatus']?.toString().toLowerCase() ?? '') ==
              'refunded') {
        setState(() {
          final idx = _orders.indexWhere((o) => _parseOrderId(o['id']) == orderId);
          if (idx >= 0) {
            final current = Map<String, dynamic>.from(_orders[idx] as Map);
            current['paymentStatus'] = 'refunded';
            _orders[idx] = current;
          }
          _feedbackMessage = res.message.isNotEmpty
              ? res.message
              : 'UPI refund confirmed.';
          _feedbackIsError = false;
        });
        widget.onOrdersUpdated?.call();
      } else {
        _setFeedback(
          res.message.isNotEmpty
              ? res.message
              : 'Refund remains Refund Pending awaiting verified provider webhook.',
          isError: !res.success,
        );
      }
    } catch (e) {
      if (mounted) {
        _setFeedback('Failed: $e', isError: true);
      }
    }
  }

  Color _getStatusBg(String status) =>
      resolveOrderStatusVisual(status).background;

  Color _getStatusTextColor(String status) =>
      resolveOrderStatusVisual(status).foreground;

  @override
  Widget build(BuildContext context) {
    return Container(
      constraints: BoxConstraints(
        maxHeight: MediaQuery.of(context).size.height * 0.8,
      ),
      decoration: const BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      child: Column(
        children: [
          Center(
            child: Container(
              width: 40,
              height: 4,
              margin: const EdgeInsets.symmetric(vertical: 10),
              decoration: BoxDecoration(
                color: Colors.grey.shade300,
                borderRadius: BorderRadius.circular(2),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Expanded(
                  child: Row(
                    children: [
                      const Icon(Icons.receipt_long, color: AppColors.primary, size: 20),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          _isAdminView
                              ? 'All Platform Orders'
                              : 'Farmer Order Management',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.w700,
                            color: AppColors.textPrimary,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
                Row(
                  children: [
                    IconButton(
                      icon: const Icon(Icons.refresh, size: 20),
                      onPressed: _isLoading ? null : _loadOrders,
                      tooltip: 'Refresh orders',
                    ),
                    IconButton(
                      icon: const Icon(Icons.close, size: 20),
                      onPressed: () => Navigator.pop(context),
                    ),
                  ],
                ),
              ],
            ),
          ),
          const Divider(height: 1),
          if (_feedbackMessage != null)
            Container(
              width: double.infinity,
              margin: const EdgeInsets.fromLTRB(16, 10, 16, 0),
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
              decoration: BoxDecoration(
                color: _feedbackIsError
                    ? AppColors.badgeAmberBg
                    : AppColors.successLight,
                borderRadius: BorderRadius.circular(10),
              ),
              child: Row(
                children: [
                  Icon(
                    _feedbackIsError
                        ? Icons.info_outline
                        : Icons.check_circle_outline,
                    size: 16,
                    color: _feedbackIsError
                        ? const Color(0xFFB45309)
                        : AppColors.primary,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      _feedbackMessage!,
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w500,
                        color: _feedbackIsError
                            ? const Color(0xFFB45309)
                            : const Color(0xFF15803D),
                      ),
                    ),
                  ),
                  IconButton(
                    icon: const Icon(Icons.close, size: 15),
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints(),
                    onPressed: () => setState(() => _feedbackMessage = null),
                  ),
                ],
              ),
            ),
          if (_isLoading)
            const Expanded(
              child: Center(child: CircularProgressIndicator(color: AppColors.primary)),
            )
          else if (_orders.isEmpty && _errorMessage != null)
            Expanded(
              child: Center(
                child: Padding(
                  padding: const EdgeInsets.all(24),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(
                        Icons.cloud_off_outlined,
                        size: 44,
                        color: Color(0xFF94A3B8),
                      ),
                      const SizedBox(height: 12),
                      Text(
                        _errorMessage!,
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          fontSize: 13.5,
                          color: Color(0xFF475569),
                        ),
                      ),
                      const SizedBox(height: 14),
                      ElevatedButton(
                        onPressed: _loadOrders,
                        style: ElevatedButton.styleFrom(
                          backgroundColor: AppColors.primary,
                          foregroundColor: Colors.white,
                        ),
                        child: const Text('Retry'),
                      ),
                    ],
                  ),
                ),
              ),
            )
          else if (_orders.isEmpty)
            const Expanded(
              child: Center(
                child: Text('No orders received yet.', style: TextStyle(color: AppColors.textSecondary)),
              ),
            )
          else
            Expanded(
              child: ListView.separated(
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
                itemCount: _orders.length,
                separatorBuilder: (_, __) => const SizedBox(height: 10),
                itemBuilder: (context, index) {
                  final o = _orders[index];
                  final status = (o['status'] ?? 'pending').toString();
                  final id = _parseOrderId(o['id']);
                  if (id == null) return const SizedBox.shrink();

                  return Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(color: AppColors.border, width: 1),
                      boxShadow: [
                        BoxShadow(
                          color: Colors.black.withOpacity(0.02),
                          blurRadius: 4,
                          offset: const Offset(0, 2),
                        ),
                      ],
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            Expanded(
                              child: Text(
                                o['orderNumber']?.toString() ?? 'ORD-0000',
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  fontSize: 13,
                                  fontWeight: FontWeight.w700,
                                  color: AppColors.textPrimary,
                                ),
                              ),
                            ),
                            const SizedBox(width: 8),
                            Container(
                              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                              decoration: BoxDecoration(
                                color: _getStatusBg(status),
                                borderRadius: BorderRadius.circular(6),
                              ),
                              child: Text(
                                status.toUpperCase(),
                                style: TextStyle(
                                  fontSize: 9.5,
                                  fontWeight: FontWeight.w700,
                                  color: _getStatusTextColor(status),
                                ),
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 6),
                        Row(
                          children: [
                            const Icon(Icons.person_outline, size: 14, color: AppColors.textSecondary),
                            const SizedBox(width: 4),
                            Expanded(
                              child: Text(
                                o['customerName']?.toString() ?? 'Customer',
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w500),
                              ),
                            ),
                            const SizedBox(width: 8),
                            Text(
                              '₹${o['totalAmount']}',
                              style: const TextStyle(
                                fontSize: 14,
                                fontWeight: FontWeight.w800,
                                color: AppColors.primary,
                              ),
                            ),
                          ],
                        ),
                        if (o['deliveryAddress'] != null) ...[
                          const SizedBox(height: 4),
                          Text(
                            o['deliveryAddress'].toString(),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontSize: 10.5, color: AppColors.textSecondary),
                          ),
                        ],
                        const SizedBox(height: 6),
                        OrderPaymentBadge(
                          paymentMethod: (o['paymentMethod'] ?? 'COD').toString(),
                          paymentStatus: (o['paymentStatus'] ?? 'pending').toString(),
                          orderStatus: status,
                        ),
                        if (o['cancellationReason'] != null &&
                            o['cancellationReason'].toString().trim().isNotEmpty) ...[
                          const SizedBox(height: 6),
                          Text(
                            'Reason: ${o['cancellationReason'].toString().trim()}',
                            style: const TextStyle(
                              fontSize: 11,
                              color: Color(0xFFB45309),
                            ),
                          ),
                        ],
                        const SizedBox(height: 10),
                        const Divider(height: 1),
                        const SizedBox(height: 8),

                        // Action Status Buttons
                        Wrap(
                          alignment: WrapAlignment.end,
                          spacing: 8,
                          runSpacing: 6,
                          children: [
                            if (_isAdminView) ...[
                              if (status == 'pending' ||
                                  status == 'confirmed' ||
                                  status == 'processing')
                                OutlinedButton(
                                  onPressed: () => _promptAdminCancel(
                                    id,
                                    (o['orderNumber'] ?? '#$id').toString(),
                                  ),
                                  style: OutlinedButton.styleFrom(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 10,
                                      vertical: 4,
                                    ),
                                    minimumSize: const Size(0, 28),
                                    side: const BorderSide(color: Colors.redAccent),
                                  ),
                                  child: const Text(
                                    'Cancel Order',
                                    style: TextStyle(
                                      fontSize: 10.5,
                                      color: Colors.redAccent,
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                ),
                              if ((o['paymentStatus']?.toString().toLowerCase() ??
                                      '') ==
                                  'refund_pending')
                                ElevatedButton(
                                  onPressed: () => _promptConfirmRefund(
                                    id,
                                    (o['orderNumber'] ?? '#$id').toString(),
                                  ),
                                  style: ElevatedButton.styleFrom(
                                    backgroundColor: AppColors.primary,
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 10,
                                      vertical: 4,
                                    ),
                                    minimumSize: const Size(0, 28),
                                  ),
                                  child: const Text(
                                    'Confirm Refund',
                                    style: TextStyle(
                                      fontSize: 10.5,
                                      color: Colors.white,
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                ),
                              if (status != 'pending' &&
                                  status != 'confirmed' &&
                                  status != 'processing' &&
                                  (o['paymentStatus']
                                              ?.toString()
                                              .toLowerCase() ??
                                          '') !=
                                      'refund_pending')
                                Text(
                                  'Order ${resolveOrderStatusVisual(status).label.toLowerCase()}',
                                  style: const TextStyle(
                                    fontSize: 11,
                                    color: AppColors.textSecondary,
                                    fontStyle: FontStyle.italic,
                                  ),
                                ),
                            ] else if (status == 'pending') ...[
                              OutlinedButton(
                                onPressed: () => _updateStatus(id, 'rejected'),
                                style: OutlinedButton.styleFrom(
                                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                                  minimumSize: const Size(0, 28),
                                  side: const BorderSide(color: Colors.redAccent),
                                ),
                                child: const Text(
                                  'Reject',
                                  style: TextStyle(fontSize: 10.5, color: Colors.redAccent),
                                ),
                              ),
                              ElevatedButton(
                                onPressed: () => _updateStatus(id, 'confirmed'),
                                style: ElevatedButton.styleFrom(
                                  backgroundColor: AppColors.primary,
                                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
                                  minimumSize: const Size(0, 28),
                                ),
                                child: const Text(
                                  'Confirm Order',
                                  style: TextStyle(fontSize: 10.5, color: Colors.white, fontWeight: FontWeight.w600),
                                ),
                              ),
                            ] else if (status == 'confirmed') ...[
                              ElevatedButton(
                                onPressed: () => _updateStatus(id, 'processing'),
                                style: ElevatedButton.styleFrom(
                                  backgroundColor: const Color(0xFF7C3AED),
                                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
                                  minimumSize: const Size(0, 28),
                                ),
                                child: const Text(
                                  'Start Processing',
                                  style: TextStyle(fontSize: 10.5, color: Colors.white, fontWeight: FontWeight.w600),
                                ),
                              ),
                            ] else if (status == 'processing') ...[
                              ElevatedButton(
                                onPressed: () => _updateStatus(id, 'shipped'),
                                style: ElevatedButton.styleFrom(
                                  backgroundColor: const Color(0xFF2563EB),
                                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
                                  minimumSize: const Size(0, 28),
                                ),
                                child: const Text(
                                  'Mark Shipped',
                                  style: TextStyle(fontSize: 10.5, color: Colors.white, fontWeight: FontWeight.w600),
                                ),
                              ),
                            ] else if (status == 'shipped') ...[
                              ElevatedButton(
                                onPressed: () => _updateStatus(id, 'delivered'),
                                style: ElevatedButton.styleFrom(
                                  backgroundColor: AppColors.success,
                                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
                                  minimumSize: const Size(0, 28),
                                ),
                                child: const Text(
                                  'Mark Delivered',
                                  style: TextStyle(fontSize: 10.5, color: Colors.white, fontWeight: FontWeight.w600),
                                ),
                              ),
                            ] else ...[
                              Text(
                                'Order ${resolveOrderStatusVisual(status).label.toLowerCase()}',
                                style: const TextStyle(fontSize: 11, color: AppColors.textSecondary, fontStyle: FontStyle.italic),
                              ),
                            ],
                          ],
                        ),
                      ],
                    ),
                  );
                },
              ),
            ),
        ],
      ),
    );
  }
}

