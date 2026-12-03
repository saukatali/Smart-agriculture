import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:agrismart/core/network/api_client.dart';
import 'package:agrismart/core/network/api_endpoints.dart';
import 'package:agrismart/models/models.dart';
import 'package:agrismart/screens/customer_order_detail_screen.dart';
import 'package:agrismart/screens/customer_orders_screen.dart';
import 'package:agrismart/widgets/farmer_orders_sheet.dart';
import 'package:agrismart/widgets/order_timeline_widget.dart';

Map<String, dynamic> _sampleOrderMap({
  int id = 101,
  String orderNumber = 'ORD-2026-101',
  String status = 'pending',
  String paymentMethod = 'UPI',
  String paymentStatus = 'paid',
  String? cancellationReason,
  List<Map<String, dynamic>>? timeline,
}) {
  return {
    'id': id,
    'orderNumber': orderNumber,
    'customerId': 2,
    'farmerId': 1,
    'farmerName': 'Ramesh Patel',
    'totalAmount': 840.0,
    'status': status,
    'deliveryAddress': 'Flat 402, Shivalik Residency, Ahmedabad',
    'paymentMethod': paymentMethod,
    'paymentStatus': paymentStatus,
    'cancellationReason': cancellationReason,
    'customerName': 'Priya Sharma',
    'createdAt': '2026-12-01T10:30:00Z',
    'updatedAt': '2026-12-01T11:00:00Z',
    'items': [
      {
        'id': 1,
        'productId': 1,
        'productName': 'Organic Wheat',
        'quantity': 12.0,
        'unit': 'kg',
        'unitPrice': 70.0,
        'subtotal': 840.0,
        'primaryImage': 'grain',
      },
    ],
    'timeline': timeline ??
        [
          {
            'status': 'pending',
            'label': 'Order Placed',
            'description': 'Awaiting farmer confirmation.',
            'state': status == 'pending' ? 'current' : 'completed',
            'timestamp': '2026-12-01T10:30:00Z',
          },
          {
            'status': 'confirmed',
            'label': 'Confirmed',
            'description': 'Farmer accepted your order.',
            'state': status == 'confirmed'
                ? 'current'
                : ((status == 'processing' ||
                        status == 'shipped' ||
                        status == 'delivered')
                    ? 'completed'
                    : 'upcoming'),
            'timestamp': status == 'pending' ? null : '2026-12-01T10:45:00Z',
          },
          {
            'status': 'processing',
            'label': 'Processing',
            'description': 'Fresh produce is being packed.',
            'state': status == 'processing'
                ? 'current'
                : ((status == 'shipped' || status == 'delivered')
                    ? 'completed'
                    : 'upcoming'),
            'timestamp': null,
          },
          {
            'status': 'shipped',
            'label': 'Shipped',
            'description': 'On the way.',
            'state': status == 'shipped'
                ? 'current'
                : (status == 'delivered' ? 'completed' : 'upcoming'),
            'timestamp': null,
          },
          {
            'status': 'delivered',
            'label': 'Delivered',
            'description': 'Delivered.',
            'state': status == 'delivered' ? 'completed' : 'upcoming',
            'timestamp': null,
          },
        ],
  };
}

Widget _wrapApp(Widget child) {
  return MaterialApp(
    home: Scaffold(body: child),
  );
}

void main() {
  group('Order Tracking Contracts & Models', () {
    test('ApiEndpoints expose new order tracking and refund routes', () {
      expect(ApiEndpoints.customerOrders, endsWith('/customer/orders'));
      expect(ApiEndpoints.customerOrderById(42), endsWith('/customer/orders/42'));
      expect(
        ApiEndpoints.customerOrderCancel(42),
        endsWith('/customer/orders/42/cancel'),
      );
      expect(
        ApiEndpoints.adminOrderCancel(42),
        endsWith('/admin/orders/42/cancel'),
      );
      expect(
        ApiEndpoints.paymentRefundConfirm,
        endsWith('/payments/refund/confirm'),
      );
    });

    test('CustomerOrder model computes lifecycle and refund labels accurately', () {
      final pendingUpi = CustomerOrder.fromJson(_sampleOrderMap());
      expect(pendingUpi.isActive, isTrue);
      expect(pendingUpi.isTerminal, isFalse);
      expect(pendingUpi.canCustomerCancel, isTrue);
      expect(pendingUpi.refundStatusLabel, 'Paid');

      final refundPending = CustomerOrder.fromJson(
        _sampleOrderMap(
          status: 'cancelled',
          paymentMethod: 'UPI',
          paymentStatus: 'refund_pending',
          cancellationReason: 'Customer changed plans',
        ),
      );
      expect(refundPending.isActive, isFalse);
      expect(refundPending.isTerminal, isTrue);
      expect(refundPending.canCustomerCancel, isFalse);
      expect(refundPending.refundStatusLabel, 'Refund Pending');

      final codCancelled = CustomerOrder.fromJson(
        _sampleOrderMap(
          status: 'rejected',
          paymentMethod: 'COD',
          paymentStatus: 'pending',
        ),
      );
      expect(codCancelled.isTerminal, isTrue);
      expect(codCancelled.refundStatusLabel, 'No Refund Needed (COD)');

      final uncapturedUpiCancelled = CustomerOrder.fromJson(
        _sampleOrderMap(
          status: 'cancelled',
          paymentMethod: 'UPI',
          paymentStatus: 'pending',
        ),
      );
      expect(uncapturedUpiCancelled.isTerminal, isTrue);
      expect(uncapturedUpiCancelled.refundStatusLabel, 'No Refund Needed (Unpaid)');

      final failedPay = CustomerOrder.fromJson(
        _sampleOrderMap(
          status: 'pending',
          paymentMethod: 'UPI',
          paymentStatus: 'failed',
        ),
      );
      expect(failedPay.refundStatusLabel, 'Payment Failed');

      final refunded = CustomerOrder.fromJson(
        _sampleOrderMap(
          status: 'cancelled',
          paymentMethod: 'UPI',
          paymentStatus: 'refunded',
        ),
      );
      expect(refunded.refundStatusLabel, 'Refunded');
    });
  });

  group('OrderTimelineWidget', () {
    testWidgets('Renders 5-stage happy path and handles null legacy timestamps',
        (tester) async {
      final order = CustomerOrder.fromJson(_sampleOrderMap(status: 'processing'));
      await tester.pumpWidget(
        _wrapApp(
          SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: OrderTimelineWidget(
              steps: order.timeline,
              currentStatus: order.status,
            ),
          ),
        ),
      );

      expect(find.text('Order Placed'), findsOneWidget);
      expect(find.text('Confirmed'), findsOneWidget);
      expect(find.text('Processing'), findsOneWidget);
      expect(find.text('Shipped'), findsOneWidget);
      expect(find.text('Delivered'), findsOneWidget);
      expect(find.text('Current'), findsOneWidget);
      expect(find.textContaining('null'), findsNothing);
    });

    testWidgets('Renders distinct Cancelled and Rejected terminal steps',
        (tester) async {
      await tester.pumpWidget(
        _wrapApp(
          const SingleChildScrollView(
            padding: EdgeInsets.all(16),
            child: OrderTimelineWidget(
              steps: [
                OrderTimelineStep(
                  status: 'pending',
                  label: 'Order Placed',
                  description: 'Placed',
                  state: 'completed',
                ),
                OrderTimelineStep(
                  status: 'rejected',
                  label: 'Rejected',
                  description: 'Order was declined by the farmer.',
                  state: 'terminated',
                  note: 'Out of fresh stock today',
                ),
              ],
              currentStatus: 'rejected',
            ),
          ),
        ),
      );

      expect(find.text('Rejected'), findsOneWidget);
      expect(find.text('Out of fresh stock today'), findsOneWidget);
      expect(find.byIcon(Icons.block_rounded), findsOneWidget);
    });
  });

  group('CustomerOrdersScreen', () {
    testWidgets('Loads orders, switches filters, and fits 320px-412px widths',
        (tester) async {
      final List<String?> requestedFilters = [];

      Future<ApiResponse> fakeFetcher({String? statusFilter}) async {
        requestedFilters.add(statusFilter);
        if (statusFilter == 'delivered') {
          return ApiResponse(
            success: true,
            statusCode: 200,
            message: 'OK',
            data: {
              'orders': [
                _sampleOrderMap(
                  id: 102,
                  orderNumber: 'ORD-DEL-102',
                  status: 'delivered',
                ),
              ],
            },
          );
        }
        return ApiResponse(
          success: true,
          statusCode: 200,
          message: 'OK',
          data: {
            'orders': [
              _sampleOrderMap(
                id: 101,
                orderNumber: 'ORD-ACT-101',
                status: 'processing',
              ),
              _sampleOrderMap(
                id: 102,
                orderNumber: 'ORD-DEL-102',
                status: 'delivered',
              ),
            ],
          },
        );
      }

      for (final width in [320.0, 375.0, 412.0]) {
        tester.view.physicalSize = Size(width, 844);
        tester.view.devicePixelRatio = 1.0;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);

        await tester.pumpWidget(
          MaterialApp(
            home: CustomerOrdersScreen(
              ordersFetcher: fakeFetcher,
            ),
          ),
        );
        await tester.pumpAndSettle();

        expect(find.text('ORD-ACT-101'), findsOneWidget);
        expect(find.text('ORD-DEL-102'), findsOneWidget);
        expect(tester.takeException(), isNull);
      }

      await tester.tap(find.widgetWithText(ChoiceChip, 'Delivered'));
      await tester.pumpAndSettle();
      expect(requestedFilters.last, 'delivered');
      expect(find.text('ORD-ACT-101'), findsNothing);
      expect(find.text('ORD-DEL-102'), findsOneWidget);
    });

    testWidgets('Displays empty and error retry states cleanly', (tester) async {
      bool shouldFail = true;
      await tester.pumpWidget(
        MaterialApp(
          home: CustomerOrdersScreen(
            ordersFetcher: ({String? statusFilter}) async {
              if (shouldFail) {
                return ApiResponse(
                  success: false,
                  statusCode: 503,
                  message: 'Service unavailable',
                );
              }
              return ApiResponse(
                success: true,
                statusCode: 200,
                message: 'OK',
                data: {'orders': []},
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Service unavailable'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);

      shouldFail = false;
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();

      expect(find.text('No orders found'), findsOneWidget);
    });

    testWidgets('Retains already-loaded orders when pull-to-refresh fails', (tester) async {
      bool shouldFail = false;
      await tester.pumpWidget(
        MaterialApp(
          home: CustomerOrdersScreen(
            ordersFetcher: ({String? statusFilter}) async {
              if (shouldFail) {
                return ApiResponse(
                  success: false,
                  statusCode: 503,
                  message: 'Refresh failed temporarily',
                );
              }
              return ApiResponse(
                success: true,
                statusCode: 200,
                message: 'OK',
                data: {
                  'orders': [
                    _sampleOrderMap(
                      id: 77,
                      orderNumber: 'ORD-KEEP-77',
                      status: 'processing',
                    ),
                  ],
                },
              );
            },
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('ORD-KEEP-77'), findsOneWidget);

      shouldFail = true;
      await tester.tap(find.widgetWithText(ChoiceChip, 'Active'));
      await tester.pumpAndSettle();

      // Existing order list remains intact with non-destructive Retry banner
      expect(find.text('ORD-KEEP-77'), findsOneWidget);
      expect(find.text('Refresh failed temporarily'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);
    });

    testWidgets('Tapping an order card opens CustomerOrderDetailScreen', (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          home: CustomerOrdersScreen(
            ordersFetcher: ({String? statusFilter}) async => ApiResponse(
              success: true,
              statusCode: 200,
              message: 'OK',
              data: {
                'orders': [
                  _sampleOrderMap(
                    id: 55,
                    orderNumber: 'ORD-NAV-55',
                    status: 'confirmed',
                  ),
                ],
              },
            ),
            orderDetailFetcher: (orderId) async => ApiResponse(
              success: true,
              statusCode: 200,
              message: 'OK',
              data: {
                'order': _sampleOrderMap(
                  id: orderId,
                  orderNumber: 'ORD-NAV-55',
                  status: 'confirmed',
                ),
              },
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      await tester.tap(find.text('ORD-NAV-55'));
      await tester.pumpAndSettle();

      expect(find.text('Order Tracking'), findsOneWidget);
      expect(find.text('Fulfillment Timeline'), findsOneWidget);
    });
  });

  group('CustomerOrderDetailScreen Polling, Lifecycle & Cancellation', () {
    testWidgets(
        'Polls every 15s while active, pauses on background and dialog, stops permanently on terminal',
        (tester) async {
      tester.view.physicalSize = const Size(390, 1100);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      int fetchCalls = 0;
      String currentStatus = 'pending';

      Future<ApiResponse> fakeDetailFetcher(int orderId) async {
        fetchCalls++;
        return ApiResponse(
          success: true,
          statusCode: 200,
          message: 'OK',
          data: {
            'order': _sampleOrderMap(
              id: orderId,
              status: currentStatus,
            ),
          },
        );
      }

      await tester.pumpWidget(
        MaterialApp(
          home: CustomerOrderDetailScreen(
            orderId: 101,
            fetchOrderDetail: fakeDetailFetcher,
            pollInterval: const Duration(seconds: 15),
          ),
        ),
      );
      await tester.pump();
      expect(fetchCalls, 1);
      expect(find.text('Cancel Order'), findsOneWidget);

      // 1st 15s tick -> transitions order to processing and hides Cancel Order
      currentStatus = 'processing';
      await tester.pump(const Duration(seconds: 15));
      await tester.pump();
      expect(fetchCalls, 2);
      expect(find.text('Processing'), findsWidgets);
      expect(find.text('Cancel Order'), findsNothing);

      // Background lifecycle pause -> zero ticks during 45s
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      await tester.pump(const Duration(seconds: 45));
      expect(fetchCalls, 2);

      // Resume -> immediate refresh (fetchCalls -> 3)
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pump();
      expect(fetchCalls, 3);

      // Transition to terminal 'delivered' -> stops polling permanently
      currentStatus = 'delivered';
      await tester.pump(const Duration(seconds: 15));
      await tester.pump();
      expect(fetchCalls, 4);

      await tester.pump(const Duration(seconds: 45));
      expect(fetchCalls, 4);
    });

    testWidgets(
        'Pauses polling while Cancel confirmation dialog is open and resumes when dismissed; shows UPI Refund Pending after cancel',
        (tester) async {
      tester.view.physicalSize = const Size(390, 1100);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      int fetchCalls = 0;
      bool cancelCalled = false;

      Future<ApiResponse> fakeDetailFetcher(int orderId) async {
        fetchCalls++;
        return ApiResponse(
          success: true,
          statusCode: 200,
          message: 'OK',
          data: {
            'order': _sampleOrderMap(
              id: orderId,
              status: cancelCalled ? 'cancelled' : 'pending',
              paymentMethod: 'UPI',
              paymentStatus: cancelCalled ? 'refund_pending' : 'paid',
            ),
          },
        );
      }

      Future<ApiResponse> fakeCancelAction(int orderId, {String? reason}) async {
        cancelCalled = true;
        return ApiResponse(
          success: true,
          statusCode: 200,
          message: 'Order cancelled and UPI refund queued.',
          data: {
            'order': _sampleOrderMap(
              id: orderId,
              status: 'cancelled',
              paymentMethod: 'UPI',
              paymentStatus: 'refund_pending',
              cancellationReason: reason,
            ),
          },
        );
      }

      await tester.pumpWidget(
        MaterialApp(
          home: CustomerOrderDetailScreen(
            orderId: 101,
            fetchOrderDetail: fakeDetailFetcher,
            cancelOrderAction: fakeCancelAction,
            pollInterval: const Duration(seconds: 15),
          ),
        ),
      );
      await tester.pump();
      expect(fetchCalls, 1);

      // Open confirmation dialog
      await tester.ensureVisible(find.text('Cancel Order'));
      await tester.pump();
      await tester.tap(find.text('Cancel Order'));
      await tester.pumpAndSettle();
      expect(find.text('Cancel This Order?'), findsOneWidget);

      // While dialog is open, polling is paused immediately
      await tester.pump(const Duration(seconds: 45));
      expect(fetchCalls, 1);

      // Dismiss dialog -> polling resumes on next 15s tick
      await tester.tap(find.text('Keep Order'));
      await tester.pumpAndSettle();

      await tester.pump(const Duration(seconds: 15));
      await tester.pump();
      expect(fetchCalls, 2);

      // Open dialog again and confirm cancel
      await tester.ensureVisible(find.text('Cancel Order'));
      await tester.pump();
      await tester.tap(find.text('Cancel Order'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Confirm Cancel'));
      await tester.pumpAndSettle();

      expect(cancelCalled, isTrue);
      expect(find.textContaining('Refund Pending'), findsWidgets);
      expect(find.text('Cancel Order'), findsNothing);

      // Terminal cancelled state stops future polling permanently
      final afterCancelCalls = fetchCalls;
      await tester.pump(const Duration(seconds: 45));
      expect(fetchCalls, afterCancelCalls);
    });

    testWidgets(
        'Pauses polling when a child route covers CustomerOrderDetailScreen and resumes when popped',
        (tester) async {
      int fetchCalls = 0;

      await tester.pumpWidget(
        MaterialApp(
          home: Builder(
            builder: (context) => Scaffold(
              body: Column(
                children: [
                  ElevatedButton(
                    onPressed: () {
                      Navigator.push(
                        context,
                        MaterialPageRoute(
                          builder: (_) => CustomerOrderDetailScreen(
                            orderId: 101,
                            fetchOrderDetail: (orderId) async {
                              fetchCalls++;
                              return ApiResponse(
                                success: true,
                                statusCode: 200,
                                message: 'OK',
                                data: {
                                  'order': _sampleOrderMap(
                                    id: orderId,
                                    status: 'confirmed',
                                  ),
                                },
                              );
                            },
                          ),
                        ),
                      );
                    },
                    child: const Text('Open Detail'),
                  ),
                ],
              ),
            ),
          ),
        ),
      );

      await tester.tap(find.text('Open Detail'));
      await tester.pumpAndSettle();
      expect(fetchCalls, 1);

      // Push an obscuring full-screen route on top of CustomerOrderDetailScreen
      final navigator = tester.state<NavigatorState>(find.byType(Navigator));
      navigator.push(
        MaterialPageRoute(
          builder: (_) => const Scaffold(body: Center(child: Text('Overlay Page'))),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Overlay Page'), findsOneWidget);

      // Polling must remain paused while covered
      await tester.pump(const Duration(seconds: 45));
      expect(fetchCalls, 1);

      // Pop back to detail screen -> triggers immediate resume refresh (2) then 15s poll (3)
      navigator.pop();
      await tester.pumpAndSettle();
      expect(fetchCalls, 2);

      await tester.pump(const Duration(seconds: 15));
      await tester.pump();
      expect(fetchCalls, 3);
    });
  });

  group('FarmerOrdersSheet Role-Aware Workflows', () {
    testWidgets(
        'Farmer workflow supports Reject->rejected and Confirm->Start Processing->Shipped->Delivered',
        (tester) async {
      tester.view.physicalSize = const Size(390, 960);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      final List<Map<String, String>> updates = [];

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: FarmerOrdersSheet(
              isAdmin: false,
              ordersFetcher: () async => ApiResponse(
                success: true,
                statusCode: 200,
                message: 'OK',
                data: {
                  'orders': [
                    _sampleOrderMap(
                      id: 1,
                      orderNumber: 'ORD-F-1',
                      status: 'pending',
                      paymentMethod: 'COD',
                      paymentStatus: 'pending',
                    ),
                    _sampleOrderMap(
                      id: 2,
                      orderNumber: 'ORD-F-2',
                      status: 'confirmed',
                    ),
                  ],
                },
              ),
              statusUpdater: (orderId, status, {reason}) async {
                updates.add({'id': '$orderId', 'status': status});
                return ApiResponse(
                  success: true,
                  statusCode: 200,
                  message: 'Updated',
                  data: {
                    'order': {'status': status},
                  },
                );
              },
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Farmer Order Management'), findsOneWidget);
      expect(find.text('Reject'), findsOneWidget);
      expect(find.text('Start Processing'), findsOneWidget);

      await tester.tap(find.text('Reject'));
      await tester.pumpAndSettle();
      expect(updates.first['status'], 'rejected');

      await tester.tap(find.text('Start Processing'));
      await tester.pumpAndSettle();
      expect(updates.last['status'], 'processing');
      expect(find.text('Mark Shipped'), findsOneWidget);
    });

    testWidgets(
        'Shows error + Retry cleanly without fake orders on API failure and avoids overflow at 320px',
        (tester) async {
      tester.view.physicalSize = const Size(320, 844);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      bool mutationAttempted = false;
      bool failLoad = true;

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: FarmerOrdersSheet(
              isAdmin: false,
              ordersFetcher: () async {
                if (failLoad) {
                  return ApiResponse(
                    success: false,
                    statusCode: 503,
                    message: 'Orders service unavailable',
                  );
                }
                return ApiResponse(
                  success: true,
                  statusCode: 200,
                  message: 'OK',
                  data: {
                    'orders': [
                      _sampleOrderMap(
                        id: 21,
                        orderNumber: 'ORD-REAL-21',
                        status: 'pending',
                        paymentMethod: 'COD',
                        paymentStatus: 'pending',
                      ),
                    ],
                  },
                );
              },
              statusUpdater: (orderId, status, {reason}) async {
                mutationAttempted = true;
                return ApiResponse(success: true, statusCode: 200, message: 'OK');
              },
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      // Never displays hardcoded demo order numbers or action buttons on error
      expect(find.text('ORD-2026-8801'), findsNothing);
      expect(find.text('Confirm Order'), findsNothing);
      expect(find.text('Orders service unavailable'), findsOneWidget);
      expect(find.text('Retry'), findsOneWidget);
      expect(mutationAttempted, isFalse);

      failLoad = false;
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();

      expect(find.text('ORD-REAL-21'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets(
        'Admin view loads all orders, enforces mandatory cancel reason >= 3 chars, and keeps 501 refund as Refund Pending',
        (tester) async {
      tester.view.physicalSize = const Size(390, 960);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      String? submittedCancelReason;
      String? submittedRefundId;
      const String gatewayPendingMsg =
          'Live gateway verification is not configured; refund remains refund_pending.';

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: FarmerOrdersSheet(
              isAdmin: true,
              ordersFetcher: () async => ApiResponse(
                success: true,
                statusCode: 200,
                message: 'OK',
                data: {
                  'orders': [
                    _sampleOrderMap(
                      id: 10,
                      orderNumber: 'ORD-ADM-10',
                      status: 'processing',
                      paymentMethod: 'UPI',
                      paymentStatus: 'paid',
                    ),
                    _sampleOrderMap(
                      id: 11,
                      orderNumber: 'ORD-ADM-11',
                      status: 'cancelled',
                      paymentMethod: 'UPI',
                      paymentStatus: 'refund_pending',
                    ),
                  ],
                },
              ),
              adminCancelAction: (orderId, reason) async {
                submittedCancelReason = reason;
                return ApiResponse(
                  success: true,
                  statusCode: 200,
                  message: 'Cancelled',
                  data: {
                    'order': {
                      'status': 'cancelled',
                      'paymentStatus': 'refund_pending',
                      'cancellationReason': reason,
                    },
                  },
                );
              },
              refundConfirmAction: (orderId, providerRefundId, {note}) async {
                submittedRefundId = providerRefundId;
                return ApiResponse(
                  success: false,
                  statusCode: 501,
                  message: gatewayPendingMsg,
                  data: {
                    'order': {'paymentStatus': 'refund_pending'},
                  },
                );
              },
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('All Platform Orders'), findsOneWidget);
      expect(find.text('Start Processing'), findsNothing);
      expect(find.text('Cancel Order'), findsOneWidget);
      expect(find.text('Confirm Refund'), findsOneWidget);

      // Admin cancel requires >= 3 non-whitespace characters
      await tester.tap(find.text('Cancel Order'));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), '  ');
      await tester.tap(find.text('Confirm Cancel'));
      await tester.pump();
      expect(submittedCancelReason, isNull);
      expect(
        find.text('Enter at least 3 non-whitespace characters.'),
        findsOneWidget,
      );

      await tester.enterText(find.byType(TextField), 'Damaged in transit');
      await tester.tap(find.text('Confirm Cancel'));
      await tester.pumpAndSettle();
      expect(submittedCancelReason, 'Damaged in transit');

      expect(find.text('Confirm Refund'), findsNWidgets(2));

      // Attempt UPI refund confirm when gateway isn't verified -> stays Refund Pending (never marked Refunded)
      await tester.tap(find.text('Confirm Refund').last);
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).first, 'rfnd_test_9988');
      await tester.tap(find.text('Mark Refunded'));
      await tester.pumpAndSettle();
      expect(submittedRefundId, 'rfnd_test_9988');
      expect(find.text(gatewayPendingMsg), findsOneWidget);
      expect(find.text('Refund Pending'), findsNWidgets(2));
      expect(find.text('Refunded'), findsNothing);
    });
  });
}
