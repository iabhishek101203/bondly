// lib/screens/payment_page.dart
//
// Secure payment flow using Razorpay server-side order creation and SDK checkout.
//
// Flow:
//   1. Flutter -> POST /api/payments/create-order/ -> gets Razorpay order_id
//   2. Flutter -> Razorpay SDK checkout (user pays on Razorpay UI)
//   3. Razorpay -> POST /api/payments/webhook/ (server-to-server, primary path)
//   4. Flutter -> POST /api/payments/verify/   (client verification, HMAC + gateway check)
//   5. Django verifies signature + captured payment -> credits tokens in wallet ledger
//
// Flutter NEVER sends payment amounts or token credits and NEVER shows success
// without backend verification confirming token credit.

import 'dart:async';
import 'package:bondly/utils/token_package.dart';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:razorpay_flutter/razorpay_flutter.dart';
import '../utils/colors.dart';
import '../services/api_service.dart';

class PaymentPage extends StatefulWidget {
  final TokenPackage package;

  const PaymentPage({super.key, required this.package});

  @override
  State<PaymentPage> createState() => _PaymentPageState();
}

class _PaymentPageState extends State<PaymentPage> {
  final ApiService _api = ApiService.instance;
  late final Razorpay _razorpay;

  int _selectedMethod = 0; // 0=UPI, 1=Card, 2=Netbanking
  bool _isProcessing = false;
  String? _errorMessage;

  /// Reused across retries until an order is successfully created, so a
  /// retried tap resumes the same server order instead of creating a new one.
  String? _pendingOrderKey;
  String? _activeOrderId;

  final List<Map<String, dynamic>> _paymentMethods = [
    {'icon': Icons.account_balance_wallet_outlined, 'label': 'UPI'},
    {'icon': Icons.credit_card_outlined,            'label': 'Card'},
    {'icon': Icons.account_balance_outlined,        'label': 'Netbanking'},
  ];

  bool get _supportsNativeRazorpay =>
      !kIsWeb &&
      (defaultTargetPlatform == TargetPlatform.android ||
          defaultTargetPlatform == TargetPlatform.iOS);

  @override
  void initState() {
    super.initState();
    _razorpay = Razorpay();
    _razorpay.on(Razorpay.EVENT_PAYMENT_SUCCESS, _handleRazorpaySuccessEvent);
    _razorpay.on(Razorpay.EVENT_PAYMENT_ERROR, _handleRazorpayErrorEvent);
    _razorpay.on(Razorpay.EVENT_EXTERNAL_WALLET, _handleExternalWalletEvent);
  }

  @override
  void dispose() {
    _razorpay.clear();
    super.dispose();
  }

  // ── Step 1: Create order on Django and launch Razorpay SDK ───────────
  Future<void> _onPay() async {
    if (!_supportsNativeRazorpay) {
      _handleError('Razorpay checkout is only available on Android and iOS devices.');
      return;
    }

    setState(() {
      _isProcessing = true;
      _errorMessage = null;
    });

    try {
      final orderResponse = await _api.createPaymentOrder(
        packageId: widget.package.id,
        idempotencyKey: _pendingOrderKey ??= ApiService.newIdempotencyKey(),
      );
      _pendingOrderKey = null; // order created; a later purchase gets a fresh key

      final orderData = Map<String, dynamic>.from(orderResponse['data'] as Map);
      final orderId = (orderData['order_id'] as String? ?? '').trim();
      final keyId = (orderData['key_id'] as String? ?? '').trim();
      final amount = (orderData['amount'] as num?)?.toInt() ?? 0;
      final currency = (orderData['currency'] as String? ?? 'INR').trim();

      if (orderId.isEmpty || keyId.isEmpty || amount <= 0) {
        _handleError('Payment gateway is not configured on the server.');
        return;
      }

      _activeOrderId = orderId;
      final firebaseUser = FirebaseAuth.instance.currentUser;
      final options = <String, dynamic>{
        'key': keyId,
        'order_id': orderId,
        'amount': amount,
        'currency': currency,
        'name': 'Bondly',
        'description': '${widget.package.totalTokens} Tokens',
        'prefill': {
          'email': firebaseUser?.email ?? '',
          'contact': firebaseUser?.phoneNumber ?? '',
        },
        'theme': {'color': '#E94057'},
      };

      _razorpay.open(options);
    } on ApiException catch (e) {
      _handleError(e.message);
    } catch (e) {
      _handleError('Could not initiate checkout: $e');
    }
  }

  void _handleRazorpaySuccessEvent(PaymentSuccessResponse response) {
    final orderId = (response.orderId ?? _activeOrderId ?? '').trim();
    final paymentId = (response.paymentId ?? '').trim();
    final signature = (response.signature ?? '').trim();
    if (orderId.isEmpty || paymentId.isEmpty || signature.isEmpty) {
      _handleError('Incomplete Razorpay payment response. Please check payment history.');
      return;
    }
    _onRazorpaySuccess(orderId, paymentId, signature);
  }

  void _handleRazorpayErrorEvent(PaymentFailureResponse response) {
    final msg = (response.message ?? '').trim();
    if (_activeOrderId != null) {
      unawaited(ApiService.instance.cancelPayment(
        razorpayOrderId: _activeOrderId!,
      ).catchError((_) => <String, dynamic>{}));
    }
    _onRazorpayError(msg.isNotEmpty ? msg : 'Payment was cancelled or failed.');
  }

  void _handleExternalWalletEvent(ExternalWalletResponse response) {
    if (!mounted) return;
    setState(() => _isProcessing = false);
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text('External wallet selected: ${response.walletName ?? 'Wallet'}'),
      ),
    );
  }

  // ── Step 3: Verify payment on Django (never credit client-side) ──────
  Future<void> _onRazorpaySuccess(
    String orderId,
    String paymentId,
    String signature,
  ) async {
    if (mounted) setState(() => _isProcessing = true);
    try {
      final result = await _api.verifyPayment(
        razorpayOrderId: orderId,
        razorpayPaymentId: paymentId,
        razorpaySignature: signature,
      );

      final data = Map<String, dynamic>.from(result['data'] as Map);
      if (data['pending'] == true) {
        if (mounted) _showPendingConfirmationDialog(orderId);
        return;
      }

      final tokensAwarded = (data['tokens_awarded'] as num?)?.toInt() ?? 0;
      if (tokensAwarded <= 0) {
        _handleError('Payment verification did not confirm token credit.');
        return;
      }

      await _api.getWallet();
      if (mounted) _showSuccessDialog(tokensAwarded);
    } on ApiException catch (e) {
      _handleError('Payment verification failed: ${e.message}');
    } catch (e) {
      _handleError('Payment verification failed: $e');
    } finally {
      if (mounted) setState(() => _isProcessing = false);
    }
  }

  void _onRazorpayError(String message) {
    _handleError(message);
  }

  void _handleError(String msg) {
    if (!mounted) return;
    setState(() {
      _isProcessing = false;
      _errorMessage = msg;
    });
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(msg), backgroundColor: Colors.redAccent),
    );
  }

  // ── Success dialog ────────────────────────────────────────────────────
  void _showSuccessDialog(int tokensAwarded) {
    showDialog(
      context: context,
      barrierDismissible: false,
      builder: (_) => AlertDialog(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
        contentPadding: const EdgeInsets.all(28),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 70, height: 70,
              decoration: const BoxDecoration(color: Color(0xFFE8F5E9), shape: BoxShape.circle),
              child: const Icon(Icons.check_circle_rounded, color: Colors.green, size: 40),
            ),
            const SizedBox(height: 16),
            const Text('Payment Successful!',
                style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold, color: AppColors.textDark)),
            const SizedBox(height: 8),
            Text(
              '$tokensAwarded tokens have been\nadded to your wallet 🎉',
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 14, color: AppColors.textGrey),
            ),
            const SizedBox(height: 24),
            SizedBox(
              width: double.infinity,
              child: ElevatedButton(
                onPressed: () {
                  Navigator.pop(context); // close dialog
                  Navigator.pop(context); // close payment page
                  Navigator.pop(context); // close add tokens screen
                },
                style: ElevatedButton.styleFrom(
                  backgroundColor: AppColors.primaryPink,
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
                  padding: const EdgeInsets.symmetric(vertical: 14),
                ),
                child: const Text('Back to Home',
                    style: TextStyle(color: Colors.white, fontWeight: FontWeight.bold)),
              ),
            ),
          ],
        ),
      ),
    );
  }

  // ── Pending capture dialog (payment authorized, awaiting capture) ─────
  void _showPendingConfirmationDialog(String orderId) {
    showDialog(
      context: context,
      barrierDismissible: false,
      builder: (_) => AlertDialog(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
        contentPadding: const EdgeInsets.all(28),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 70, height: 70,
              decoration: BoxDecoration(color: Colors.orange.shade50, shape: BoxShape.circle),
              child: const Icon(Icons.hourglass_top_rounded, color: Colors.orange, size: 40),
            ),
            const SizedBox(height: 16),
            const Text('Payment Pending',
                style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold, color: AppColors.textDark)),
            const SizedBox(height: 8),
            Text(
              'Order ID: $orderId\n\n'
              'Your payment is awaiting confirmation from Razorpay. '
              'Tokens will be credited automatically once captured.',
              textAlign: TextAlign.center,
              style: const TextStyle(fontSize: 13, color: AppColors.textGrey),
            ),
            const SizedBox(height: 24),
            SizedBox(
              width: double.infinity,
              child: ElevatedButton(
                onPressed: () => Navigator.pop(context),
                style: ElevatedButton.styleFrom(
                  backgroundColor: AppColors.primaryPink,
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
                ),
                child: const Text('OK', style: TextStyle(color: Colors.white, fontWeight: FontWeight.bold)),
              ),
            ),
          ],
        ),
      ),
    );
  }

  // ── Build ─────────────────────────────────────────────────────────────
  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppColors.background,
      body: SafeArea(
        child: Column(
          children: [
            // ── App Bar ─────────────────────────────────────────
            Padding(
              padding: const EdgeInsets.fromLTRB(8, 12, 16, 0),
              child: Row(
                children: [
                  IconButton(
                    onPressed: () => Navigator.pop(context),
                    icon: const Icon(Icons.arrow_back_ios_new_rounded, color: AppColors.textDark),
                  ),
                  const Text('Checkout',
                      style: TextStyle(fontSize: 20, fontWeight: FontWeight.bold, color: AppColors.textDark)),
                ],
              ),
            ),

            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(20),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    // ── Error banner ──────────────────────────────
                    if (_errorMessage != null)
                      Container(
                        margin: const EdgeInsets.only(bottom: 16),
                        padding: const EdgeInsets.all(14),
                        decoration: BoxDecoration(
                          color: Colors.red.shade50,
                          borderRadius: BorderRadius.circular(12),
                          border: Border.all(color: Colors.red.shade200),
                        ),
                        child: Row(
                          children: [
                            const Icon(Icons.error_outline, color: Colors.redAccent, size: 20),
                            const SizedBox(width: 10),
                            Expanded(child: Text(_errorMessage!,
                                style: const TextStyle(color: Colors.redAccent, fontSize: 13))),
                          ],
                        ),
                      ),

                    // ── Order Summary ─────────────────────────────
                    Container(
                      padding: const EdgeInsets.all(20),
                      decoration: BoxDecoration(
                        gradient: AppColors.headerGradient,
                        borderRadius: BorderRadius.circular(20),
                      ),
                      child: Row(
                        children: [
                          const Text('🪙', style: TextStyle(fontSize: 40)),
                          const SizedBox(width: 16),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text('${widget.package.totalTokens} Tokens',
                                    style: const TextStyle(fontSize: 22, fontWeight: FontWeight.bold, color: Colors.white)),
                                if (widget.package.bonusTokens != null)
                                  Text('Includes +${widget.package.bonusTokens} bonus tokens',
                                      style: const TextStyle(fontSize: 12, color: Colors.white70)),
                              ],
                            ),
                          ),
                          Text('₹${widget.package.priceInr.toStringAsFixed(0)}',
                              style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w900, color: Colors.white)),
                        ],
                      ),
                    ),
                    const SizedBox(height: 28),

                    // ── Payment Method ────────────────────────────
                    const Text('Payment Method',
                        style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold, color: AppColors.textDark)),
                    const SizedBox(height: 14),
                    Row(
                      children: List.generate(
                        _paymentMethods.length,
                        (i) => Expanded(
                          child: GestureDetector(
                            onTap: () => setState(() => _selectedMethod = i),
                            child: Container(
                              margin: EdgeInsets.only(right: i < _paymentMethods.length - 1 ? 10 : 0),
                              padding: const EdgeInsets.symmetric(vertical: 14),
                              decoration: BoxDecoration(
                                color: _selectedMethod == i
                                    ? AppColors.primaryPink.withValues(alpha: 0.08)
                                    : Colors.white,
                                borderRadius: BorderRadius.circular(14),
                                border: Border.all(
                                  color: _selectedMethod == i ? AppColors.primaryPink : Colors.grey.shade200,
                                  width: _selectedMethod == i ? 2 : 1,
                                ),
                              ),
                              child: Column(
                                children: [
                                  Icon(_paymentMethods[i]['icon'] as IconData,
                                      color: _selectedMethod == i ? AppColors.primaryPink : AppColors.textGrey,
                                      size: 22),
                                  const SizedBox(height: 4),
                                  Text(_paymentMethods[i]['label'] as String,
                                      style: TextStyle(
                                        fontSize: 12,
                                        fontWeight: FontWeight.w600,
                                        color: _selectedMethod == i ? AppColors.primaryPink : AppColors.textGrey,
                                      )),
                                ],
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(height: 28),

                    // ── Price Breakdown ───────────────────────────
                    Container(
                      padding: const EdgeInsets.all(16),
                      decoration: BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.circular(16),
                        boxShadow: [
                          BoxShadow(color: Colors.black.withValues(alpha: 0.04), blurRadius: 8, offset: const Offset(0, 2))
                        ],
                      ),
                      child: Column(
                        children: [
                          _priceRow('Tokens', '${widget.package.tokens}'),
                          if (widget.package.bonusTokens != null) ...[
                            const SizedBox(height: 8),
                            _priceRow('Bonus Tokens', '+${widget.package.bonusTokens}', valueColor: Colors.green),
                          ],
                          const Divider(height: 20),
                          _priceRow('Total', '₹${widget.package.priceInr.toStringAsFixed(0)}', isBold: true),
                        ],
                      ),
                    ),
                    const SizedBox(height: 12),

                    // ── Security note ─────────────────────────────
                    const Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Icon(Icons.lock_rounded, size: 13, color: AppColors.textGrey),
                        SizedBox(width: 5),
                        Text('100% Secure · Powered by Razorpay',
                            style: TextStyle(fontSize: 11, color: AppColors.textGrey)),
                      ],
                    ),
                  ],
                ),
              ),
            ),

            // ── Pay Button ──────────────────────────────────────
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
              child: SizedBox(
                width: double.infinity,
                height: 56,
                child: ElevatedButton(
                  onPressed: _isProcessing ? null : _onPay,
                  style: ElevatedButton.styleFrom(
                    backgroundColor: AppColors.primaryPink,
                    disabledBackgroundColor: AppColors.primaryPink.withValues(alpha: 0.6),
                    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(28)),
                    elevation: 4,
                    shadowColor: AppColors.primaryPink.withValues(alpha: 0.4),
                  ),
                  child: _isProcessing
                      ? const SizedBox(
                          width: 22, height: 22,
                          child: CircularProgressIndicator(color: Colors.white, strokeWidth: 2.5))
                      : Text('Pay ₹${widget.package.priceInr.toStringAsFixed(0)}',
                          style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold, color: Colors.white)),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _priceRow(String label, String value, {bool isBold = false, Color? valueColor}) {
    return Row(
      mainAxisAlignment: MainAxisAlignment.spaceBetween,
      children: [
        Text(label,
            style: TextStyle(
                fontSize: 14,
                color: AppColors.textGrey,
                fontWeight: isBold ? FontWeight.bold : FontWeight.normal)),
        Text(value,
            style: TextStyle(
                fontSize: 14,
                fontWeight: isBold ? FontWeight.bold : FontWeight.w500,
                color: valueColor ?? (isBold ? AppColors.textDark : AppColors.textGrey))),
      ],
    );
  }
}
