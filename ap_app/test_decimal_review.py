from types import SimpleNamespace

from django.test import SimpleTestCase

from .views import _reconciliation_error_summary


class DecimalReviewTests(SimpleTestCase):
    def test_decimal_difference_is_eligible_alongside_other_errors(self):
        row = SimpleNamespace(reconciliation_details={
            'failed_checks': ['goods_value', 'tax_amount', 'vendor_gst'],
            'values': {'ocr': {'goods_value': '100.50', 'tax_amount': '20.00'},
                       'due_report': {'goods_value': '100.00', 'tax_amount': '25.00'}},
        })
        reasons, eligible = _reconciliation_error_summary(row)
        self.assertEqual(eligible, ['goods_value'])
        self.assertEqual(len(reasons), 3)

    def test_missing_and_large_differences_are_not_eligible(self):
        row = SimpleNamespace(reconciliation_details={
            'failed_checks': ['goods_value', 'tax_amount'],
            'values': {'ocr': {'goods_value': None, 'tax_amount': '22'},
                       'due_report': {'goods_value': '100', 'tax_amount': '20'}},
        })
        self.assertEqual(_reconciliation_error_summary(row)[1], [])

