from datetime import date, datetime
from decimal import Decimal

from django.test import SimpleTestCase

from .ap_review_service import _compare_icici_rows


class IciciComparisonTests(SimpleTestCase):
    def setUp(self):
        self.expected = {
            'id': 1, 'invoice_no': 'A1', 'bnf_name': 'ACME Traders  29ABCDE1234F1Z5',
            'account_number': '123456', 'ifsc_code': 'ABCD0123456', 'amount': Decimal('1000.00'),
        }
        self.bank = {
            'Pymt_Prod_Type_Code': ' pab_vendor ', 'Pymt_Mode': 'NEFT',
            'Beneficiary Name': ' Acme Traders ', 'Beneficiary Account No': ' 123456.0 ',
            'Bene_IFSC_Code': 'abcd0123456', 'Amount': '1,000.00',
            'Pymt_Date': datetime(2026, 11, 29), 'Status': 'SUCCESS',
        }
        self.payment_date = date(2026, 11, 29)

    def test_normalized_matching_ignores_order_and_extra_columns(self):
        second = {**self.expected, 'id': 2, 'invoice_no': 'A2', 'amount': Decimal('200.00')}
        bank_second = {**self.bank, 'Amount': '200', 'Pymt_Date': '2026-11-29'}
        result = _compare_icici_rows([self.expected, second], [bank_second, self.bank], self.payment_date)
        self.assertTrue(result['matches'])
        self.assertEqual([row['bank_row'] for row in result['row_results']], [3, 2])

    def test_duplicate_rows_are_matched_one_to_one(self):
        result = _compare_icici_rows([self.expected, {**self.expected, 'id': 2}], [self.bank], self.payment_date)
        self.assertFalse(result['matches'])
        self.assertEqual(result['matched_rows'], 1)
        self.assertEqual(result['missing_rows'], 1)

    def test_amount_and_name_differences_are_partial(self):
        bank = {**self.bank, 'Beneficiary Name': 'Another Vendor', 'Amount': '999.50'}
        result = _compare_icici_rows([self.expected], [bank], self.payment_date)
        self.assertFalse(result['matches'])
        self.assertEqual(result['row_results'][0]['status'], 'PARTIAL_MATCH')
        self.assertEqual(result['row_results'][0]['differences']['amount'], {'expected': '1000.00', 'bank': '999.50'})
        self.assertIn('beneficiary_name', result['row_results'][0]['differences'])

    def test_missing_or_wrong_anchor_is_not_partial(self):
        for value in ('', 'WRONG'):
            result = _compare_icici_rows([self.expected], [{**self.bank, 'Bene_IFSC_Code': value}], self.payment_date)
            self.assertEqual(result['row_results'][0]['status'], 'MISSING')
            self.assertEqual(result['unexpected_rows'], 1)
