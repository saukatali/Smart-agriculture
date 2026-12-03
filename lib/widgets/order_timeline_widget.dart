import 'package:flutter/material.dart';
import '../models/models.dart';
import '../theme/app_colors.dart';
import 'order_status_badge.dart';

class OrderTimelineWidget extends StatelessWidget {
  final List<OrderTimelineStep> steps;
  final String currentStatus;

  const OrderTimelineWidget({
    super.key,
    required this.steps,
    required this.currentStatus,
  });

  static const List<Map<String, String>> _happyStages = [
    {
      'status': 'pending',
      'label': 'Order Placed',
      'description': 'Awaiting farmer confirmation.',
    },
    {
      'status': 'confirmed',
      'label': 'Confirmed',
      'description': 'Farmer accepted your order.',
    },
    {
      'status': 'processing',
      'label': 'Processing',
      'description': 'Fresh produce is being packed for dispatch.',
    },
    {
      'status': 'shipped',
      'label': 'Shipped',
      'description': 'Order is on the way to your address.',
    },
    {
      'status': 'delivered',
      'label': 'Delivered',
      'description': 'Order has been delivered.',
    },
  ];

  List<OrderTimelineStep> _effectiveSteps() {
    if (steps.isNotEmpty) return steps;
    final normalized = currentStatus.toLowerCase();
    if (normalized == 'cancelled' || normalized == 'rejected') {
      return [
        const OrderTimelineStep(
          status: 'pending',
          label: 'Order Placed',
          description: 'Awaiting farmer confirmation.',
          state: 'completed',
        ),
        OrderTimelineStep(
          status: normalized,
          label: normalized == 'rejected' ? 'Rejected' : 'Cancelled',
          description: normalized == 'rejected'
              ? 'Order was declined by the farmer.'
              : 'Order was cancelled before dispatch.',
          state: 'terminated',
        ),
      ];
    }
    final activeIdx = _happyStages.indexWhere((s) => s['status'] == normalized);
    final resolvedIdx = activeIdx >= 0 ? activeIdx : 0;
    return List.generate(_happyStages.length, (i) {
      final meta = _happyStages[i];
      String state;
      if (i < resolvedIdx) {
        state = 'completed';
      } else if (i == resolvedIdx) {
        state = normalized == 'delivered' ? 'completed' : 'current';
      } else {
        state = 'upcoming';
      }
      return OrderTimelineStep(
        status: meta['status']!,
        label: meta['label']!,
        description: meta['description']!,
        state: state,
      );
    });
  }

  @override
  Widget build(BuildContext context) {
    final effective = _effectiveSteps();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: List.generate(effective.length, (index) {
        final step = effective[index];
        final isLast = index == effective.length - 1;
        return _TimelineRow(
          step: step,
          isLast: isLast,
        );
      }),
    );
  }
}

class _TimelineRow extends StatelessWidget {
  final OrderTimelineStep step;
  final bool isLast;

  const _TimelineRow({
    required this.step,
    required this.isLast,
  });

  @override
  Widget build(BuildContext context) {
    final bool isCompleted = step.isCompleted;
    final bool isCurrent = step.isCurrent;
    final bool isTerminated = step.isTerminated;
    final bool isRejected = step.status == 'rejected';

    final Color nodeColor;
    final Color lineColor;
    final Widget iconWidget;

    if (isTerminated) {
      nodeColor = isRejected ? const Color(0xFFC2410C) : const Color(0xFFDC2626);
      lineColor = const Color(0xFFE2E8F0);
      iconWidget = Icon(
        isRejected ? Icons.block_rounded : Icons.cancel_rounded,
        size: 16,
        color: Colors.white,
      );
    } else if (isCompleted) {
      nodeColor = AppColors.primary;
      lineColor = AppColors.primary;
      iconWidget = const Icon(Icons.check_rounded, size: 15, color: Colors.white);
    } else if (isCurrent) {
      nodeColor = AppColors.primary;
      lineColor = const Color(0xFFE2E8F0);
      iconWidget = Container(
        width: 10,
        height: 10,
        decoration: const BoxDecoration(
          color: Colors.white,
          shape: BoxShape.circle,
        ),
      );
    } else {
      nodeColor = const Color(0xFFCBD5E1);
      lineColor = const Color(0xFFE2E8F0);
      iconWidget = Container(
        width: 8,
        height: 8,
        decoration: const BoxDecoration(
          color: Colors.white,
          shape: BoxShape.circle,
        ),
      );
    }

    final formattedTs = formatOrderDateTime(step.timestamp);
    final bool hasTimestamp = formattedTs.isNotEmpty;
    final String? noteText =
        (step.note != null && step.note!.trim().isNotEmpty) ? step.note!.trim() : null;

    return IntrinsicHeight(
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SizedBox(
            width: 30,
            child: Column(
              children: [
                Container(
                  width: 26,
                  height: 26,
                  decoration: BoxDecoration(
                    color: nodeColor,
                    shape: BoxShape.circle,
                    border: isCurrent
                        ? Border.all(
                            color: AppColors.primarySurface,
                            width: 3,
                          )
                        : null,
                  ),
                  alignment: Alignment.center,
                  child: iconWidget,
                ),
                if (!isLast)
                  Expanded(
                    child: Container(
                      width: 2.5,
                      margin: const EdgeInsets.symmetric(vertical: 3),
                      color: lineColor,
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Padding(
              padding: EdgeInsets.only(bottom: isLast ? 4 : 18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Wrap(
                    spacing: 8,
                    runSpacing: 4,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      Text(
                        step.label,
                        style: TextStyle(
                          fontSize: 14,
                          fontWeight: (isCurrent || isTerminated)
                              ? FontWeight.w700
                              : FontWeight.w600,
                          color: isTerminated
                              ? nodeColor
                              : (step.isUpcoming
                                  ? const Color(0xFF94A3B8)
                                  : const Color(0xFF0F172A)),
                        ),
                      ),
                      if (isCurrent)
                        Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 7,
                            vertical: 2,
                          ),
                          decoration: BoxDecoration(
                            color: AppColors.primarySurface,
                            borderRadius: BorderRadius.circular(10),
                          ),
                          child: const Text(
                            'Current',
                            style: TextStyle(
                              fontSize: 10,
                              fontWeight: FontWeight.w700,
                              color: AppColors.primary,
                            ),
                          ),
                        ),
                    ],
                  ),
                  if (step.description.isNotEmpty) ...[
                    const SizedBox(height: 2),
                    Text(
                      step.description,
                      style: TextStyle(
                        fontSize: 12,
                        color: step.isUpcoming
                            ? const Color(0xFF94A3B8)
                            : const Color(0xFF475569),
                      ),
                    ),
                  ],
                  if (hasTimestamp) ...[
                    const SizedBox(height: 3),
                    Text(
                      formattedTs,
                      style: const TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w500,
                        color: Color(0xFF64748B),
                      ),
                    ),
                  ] else if (isCompleted || isCurrent) ...[
                    const SizedBox(height: 3),
                    const Text(
                      'Completed',
                      style: TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w500,
                        color: Color(0xFF94A3B8),
                      ),
                    ),
                  ],
                  if (noteText != null) ...[
                    const SizedBox(height: 6),
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 10,
                        vertical: 7,
                      ),
                      decoration: BoxDecoration(
                        color: isTerminated
                            ? (isRejected
                                ? const Color(0xFFFFF7ED)
                                : const Color(0xFFFEF2F2))
                            : const Color(0xFFF8FAFC),
                        borderRadius: BorderRadius.circular(8),
                        border: Border.all(
                          color: isTerminated
                              ? (isRejected
                                  ? const Color(0xFFFED7AA)
                                  : const Color(0xFFFECACA))
                              : const Color(0xFFE2E8F0),
                        ),
                      ),
                      child: Text(
                        noteText,
                        style: TextStyle(
                          fontSize: 12,
                          color: isTerminated
                              ? nodeColor
                              : const Color(0xFF475569),
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

