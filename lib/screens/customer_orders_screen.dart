import 'package:flutter/material.dart';
import '../models/models.dart';
import '../services/api_service.dart';
import '../theme/app_colors.dart';
import '../widgets/agrismart_app_bar.dart';
import '../widgets/agrismart_bottom_nav.dart';
import '../widgets/crop_visual_widget.dart';
import '../widgets/notifications_sheet.dart';
import '../widgets/order_status_badge.dart';
import 'customer_order_detail_screen.dart';

typedef CustomerOrdersFetcher = Future<ApiResponse> Function({String? statusFilter});

class _OrderFilterChipSpec {
  final String key;
  final String label;

  const _OrderFilterChipSpec(this.key, this.label);
}

const List<_OrderFilterChipSpec> _orderFilters = [
  _OrderFilterChipSpec('all', 'All'),
  _OrderFilterChipSpec('active', 'Active'),
  _OrderFilterChipSpec('delivered', 'Delivered'),
  _OrderFilterChipSpec('cancelled_rejected', 'Cancelled / Rejected'),
];

class CustomerOrdersScreen extends StatefulWidget {
  final ValueChanged<int>? onNavTap;
  final int currentNavIndex;
  final CustomerOrdersFetcher? ordersFetcher;
  final CustomerOrderDetailFetcher? orderDetailFetcher;
  final CustomerOrderCancelAction? cancelOrderAction;
  final Duration detailPollInterval;

  const CustomerOrdersScreen({
    super.key,
    this.onNavTap,
    this.currentNavIndex = 2,
    this.ordersFetcher,
    this.orderDetailFetcher,
    this.cancelOrderAction,
    this.detailPollInterval = const Duration(seconds: 15),
  });

  @override
  State<CustomerOrdersScreen> createState() => _CustomerOrdersScreenState();
}

class _CustomerOrdersScreenState extends State<CustomerOrdersScreen> {
  List<CustomerOrder> _orders = [];
  bool _isLoading = true;
  String? _errorMessage;
  String? _refreshErrorMessage;
  String _selectedFilter = 'all';

  @override
  void initState() {
    super.initState();
    _loadOrders();
  }

  Future<void> _loadOrders({bool showSpinner = true}) async {
    if (showSpinner && mounted) {
      setState(() {
        _isLoading = true;
        _errorMessage = null;
        _refreshErrorMessage = null;
      });
    }

    try {
      final fetcher = widget.ordersFetcher ?? ApiService().getCustomerOrders;
      final res = await fetcher(statusFilter: _selectedFilter);
      if (!mounted) return;

      if (res.success && res.data is Map) {
        final rawOrders = res.data['orders'];
        final parsed = rawOrders is List
            ? rawOrders
                .whereType<Map>()
                .map((e) => CustomerOrder.fromJson(Map<String, dynamic>.from(e)))
                .toList()
            : <CustomerOrder>[];

        setState(() {
          _orders = parsed;
          _isLoading = false;
          _errorMessage = null;
          _refreshErrorMessage = null;
        });
      } else {
        final errText = res.message.isNotEmpty
            ? res.message
            : 'Failed to load your orders.';
        setState(() {
          _isLoading = false;
          if (_orders.isEmpty) {
            _errorMessage = errText;
            _refreshErrorMessage = null;
          } else {
            _errorMessage = null;
            _refreshErrorMessage = errText;
          }
        });
      }
    } catch (_) {
      if (!mounted) return;
      const errText = 'Unable to connect right now. Please try again.';
      setState(() {
        _isLoading = false;
        if (_orders.isEmpty) {
          _errorMessage = errText;
          _refreshErrorMessage = null;
        } else {
          _errorMessage = null;
          _refreshErrorMessage = errText;
        }
      });
    }
  }

  void _selectFilter(String filterKey) {
    if (_selectedFilter == filterKey) return;
    setState(() => _selectedFilter = filterKey);
    _loadOrders();
  }

  Future<void> _openOrderDetail(CustomerOrder order) async {
    await Navigator.push(
      context,
      MaterialPageRoute(
        builder: (_) => CustomerOrderDetailScreen(
          orderId: order.id,
          initialOrder: order,
          fetchOrderDetail: widget.orderDetailFetcher,
          cancelOrderAction: widget.cancelOrderAction,
          pollInterval: widget.detailPollInterval,
        ),
      ),
    );
    if (mounted) {
      await _loadOrders(showSpinner: false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final bool embeddedInShell = widget.onNavTap != null;

    return Scaffold(
      backgroundColor: const Color(0xFFF8FAFC),
      appBar: embeddedInShell
          ? AgriSmartAppBar(
              onNotificationTap: () => NotificationsSheet.show(context),
            )
          : AppBar(
              backgroundColor: Colors.white,
              surfaceTintColor: Colors.white,
              elevation: 0,
              leading: IconButton(
                icon: const Icon(Icons.arrow_back_ios_new, size: 18),
                onPressed: () => Navigator.pop(context),
              ),
              title: const Text(
                'My Orders',
                style: TextStyle(
                  fontSize: 17,
                  fontWeight: FontWeight.w700,
                  color: Color(0xFF0F172A),
                ),
              ),
            ),
      body: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 440),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              _buildHeaderAndFilters(embeddedInShell),
              Expanded(child: _buildOrderListBody()),
            ],
          ),
        ),
      ),
      bottomNavigationBar: embeddedInShell
          ? AgriSmartBottomNav(
              currentIndex: widget.currentNavIndex,
              onTap: widget.onNavTap!,
            )
          : null,
    );
  }

  Widget _buildHeaderAndFilters(bool embeddedInShell) {
    return Container(
      width: double.infinity,
      color: Colors.white,
      padding: EdgeInsets.fromLTRB(16, embeddedInShell ? 14 : 6, 16, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (embeddedInShell) ...[
            const Text(
              'My Orders',
              style: TextStyle(
                fontSize: 20,
                fontWeight: FontWeight.w800,
                color: Color(0xFF0F172A),
              ),
            ),
            const SizedBox(height: 2),
          ],
          const Text(
            'Track live farm fulfillment, refunds, and delivery updates',
            style: TextStyle(fontSize: 12, color: Color(0xFF64748B)),
          ),
          const SizedBox(height: 12),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: _orderFilters.map((spec) {
                final bool selected = _selectedFilter == spec.key;
                return Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: ChoiceChip(
                    label: Text(spec.label),
                    selected: selected,
                    onSelected: (_) => _selectFilter(spec.key),
                    selectedColor: AppColors.primary,
                    backgroundColor: const Color(0xFFF1F5F9),
                    labelStyle: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                      color: selected ? Colors.white : const Color(0xFF334155),
                    ),
                    side: BorderSide.none,
                    showCheckmark: false,
                  ),
                );
              }).toList(),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildOrderListBody() {
    if (_isLoading) {
      return const Center(child: CircularProgressIndicator());
    }

    if (_orders.isEmpty && _errorMessage != null) {
      return RefreshIndicator(
        onRefresh: () => _loadOrders(showSpinner: false),
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.all(24),
          children: [
            const SizedBox(height: 48),
            const Icon(
              Icons.cloud_off_outlined,
              size: 46,
              color: Color(0xFF94A3B8),
            ),
            const SizedBox(height: 12),
            Text(
              _errorMessage!,
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 14, color: Color(0xFF475569)),
            ),
            const SizedBox(height: 14),
            Center(
              child: ElevatedButton(
                onPressed: _loadOrders,
                style: ElevatedButton.styleFrom(
                  backgroundColor: AppColors.primary,
                  foregroundColor: Colors.white,
                ),
                child: const Text('Retry'),
              ),
            ),
          ],
        ),
      );
    }

    if (_orders.isEmpty) {
      return RefreshIndicator(
        onRefresh: () => _loadOrders(showSpinner: false),
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.all(24),
          children: [
            const SizedBox(height: 56),
            const Icon(
              Icons.shopping_bag_outlined,
              size: 48,
              color: Color(0xFF94A3B8),
            ),
            const SizedBox(height: 12),
            const Text(
              'No orders found',
              textAlign: TextAlign.center,
              style: TextStyle(
                fontSize: 16,
                fontWeight: FontWeight.w700,
                color: Color(0xFF0F172A),
              ),
            ),
            const SizedBox(height: 6),
            Text(
              _selectedFilter == 'all'
                  ? 'Fresh farm orders you place will appear here for live tracking.'
                  : 'Try another filter or pull down to refresh.',
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 13, color: Color(0xFF64748B)),
            ),
            if (widget.onNavTap != null && _selectedFilter == 'all') ...[
              const SizedBox(height: 16),
              Center(
                child: ElevatedButton(
                  onPressed: () => widget.onNavTap!(1),
                  style: ElevatedButton.styleFrom(
                    backgroundColor: AppColors.primary,
                    foregroundColor: Colors.white,
                  ),
                  child: const Text('Browse Marketplace'),
                ),
              ),
            ],
          ],
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: () => _loadOrders(showSpinner: false),
      child: ListView.builder(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
        itemCount: _orders.length + (_refreshErrorMessage != null ? 1 : 0),
        itemBuilder: (context, index) {
          if (_refreshErrorMessage != null && index == 0) {
            return Container(
              margin: const EdgeInsets.only(bottom: 12),
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
              decoration: BoxDecoration(
                color: AppColors.badgeAmberBg,
                borderRadius: BorderRadius.circular(12),
              ),
              child: Row(
                children: [
                  const Icon(Icons.wifi_off_rounded, size: 16, color: Color(0xFFB45309)),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      _refreshErrorMessage!,
                      style: const TextStyle(fontSize: 12, color: Color(0xFFB45309)),
                    ),
                  ),
                  TextButton(
                    onPressed: () => _loadOrders(showSpinner: false),
                    style: TextButton.styleFrom(
                      padding: const EdgeInsets.symmetric(horizontal: 8),
                      minimumSize: const Size(0, 28),
                    ),
                    child: const Text('Retry', style: TextStyle(fontSize: 12)),
                  ),
                ],
              ),
            );
          }
          final orderIndex = _refreshErrorMessage != null ? index - 1 : index;
          return _buildOrderCard(_orders[orderIndex]);
        },
      ),
    );
  }

  Widget _buildOrderCard(CustomerOrder order) {
    final CustomerOrderItem? firstItem =
        order.items.isNotEmpty ? order.items.first : null;
    final int remainingCount =
        order.items.length > 1 ? order.items.length - 1 : 0;
    final String dateText = formatOrderShortDate(order.createdAt);

    return GestureDetector(
      onTap: () => _openOrderDetail(order),
      child: Container(
        margin: const EdgeInsets.only(bottom: 12),
        padding: const EdgeInsets.all(14),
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
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w800,
                      color: Color(0xFF0F172A),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                OrderStatusBadge(status: order.status),
              ],
            ),
            const SizedBox(height: 6),
            Wrap(
              spacing: 8,
              runSpacing: 4,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                if (dateText.isNotEmpty)
                  Text(
                    dateText,
                    style: const TextStyle(
                      fontSize: 12,
                      color: Color(0xFF64748B),
                    ),
                  ),
                OrderPaymentBadge(
                  paymentMethod: order.paymentMethod,
                  paymentStatus: order.paymentStatus,
                  orderStatus: order.status,
                ),
              ],
            ),
            const SizedBox(height: 12),
            if (firstItem != null)
              Row(
                children: [
                  CropVisualWidget(
                    cropType: firstItem.primaryImage ?? 'grain',
                    productName: firstItem.productName,
                    width: 48,
                    height: 48,
                    borderRadius: 10,
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          remainingCount > 0
                              ? '${firstItem.productName} + $remainingCount more'
                              : firstItem.productName,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 14,
                            fontWeight: FontWeight.w600,
                            color: Color(0xFF0F172A),
                          ),
                        ),
                        const SizedBox(height: 3),
                        Text(
                          '${formatOrderQuantity(firstItem.quantity, firstItem.unit)} @ ${formatOrderCurrency(firstItem.unitPrice)} • ${order.farmerName}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 12,
                            color: Color(0xFF64748B),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              )
            else
              Text(
                'Order from ${order.farmerName}',
                style: const TextStyle(
                  fontSize: 13,
                  color: Color(0xFF475569),
                ),
              ),
            const Divider(height: 18),
            Row(
              children: [
                Text(
                  formatOrderCurrency(order.totalAmount),
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w800,
                    color: AppColors.primary,
                  ),
                ),
                const Spacer(),
                const Text(
                  'Track Order',
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                    color: AppColors.primary,
                  ),
                ),
                const SizedBox(width: 4),
                const Icon(
                  Icons.arrow_forward_ios_rounded,
                  size: 12,
                  color: AppColors.primary,
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
