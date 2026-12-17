import csv
import io
from decimal import Decimal

from django.test import SimpleTestCase
from openpyxl import load_workbook

from .ap_review_service import _compare_icici_rows
from .payment_file_service import generate_payment_file_content, generate_payment_file_xlsx, payment_mode_for_ifsc
from datetime import date


class PaymentModeTests(SimpleTestCase):
    def test_bank_mode_rules_and_missing_ifsc(self):
        for bank, ifsc, expected in [
            ('ICICI', 'icic0001234', 'FT'),
            ('ICICI', 'SBIN0001234', 'NEFT'),
            ('SBI', 'sbin0001234', 'DCR'),
            ('SBI', 'ICIC0001234', 'NEFT'),
            ('SBI', '', None),
            ('ICICI', 'ICIC-invalid', None),
        ]:
            with self.subTest(bank=bank, ifsc=ifsc):
                self.assertEqual(payment_mode_for_ifsc(bank, ifsc), expected)

    def test_csv_and_excel_use_per_row_mode(self):
        rows = [
            {'ifsc_code': 'ICIC0001234', 'amount': Decimal('100.00')},
            {'ifsc_code': 'SBIN0001234', 'amount': Decimal('200.00')},
        ]
        for bank, column, expected in [('ICICI', 'PYMT_MODE', ['FT', 'NEFT']), ('SBI', 'TYPE', ['NEFT', 'DCR'])]:
            with self.subTest(bank=bank):
                csv_rows = list(csv.DictReader(io.StringIO(generate_payment_file_content(bank, rows).decode('utf-8'))))
                self.assertEqual([row[column] for row in csv_rows], expected)
                workbook = load_workbook(io.BytesIO(generate_payment_file_xlsx(bank, rows)), data_only=True)
                values = list(workbook.active.values)
                index = values[0].index(column)
                self.assertEqual([row[index] for row in values[1:]], expected)

    def test_icici_bank_comparison_expects_ft_for_icici_ifsc(self):
        expected = [{'id': 1, 'invoice_no': 'INV', 'bnf_name': 'Vendor',
                     'account_number': '123456', 'ifsc_code': 'ICIC0001234', 'amount': Decimal('100.00')}]
        bank = [{'Pymt_Prod_Type_Code': 'PAB_VENDOR', 'Pymt_Mode': 'FT', 'Beneficiary Name': 'Vendor',
                 'Beneficiary Account No': '123456', 'Bene_IFSC_Code': 'ICIC0001234',
                 'Amount': '100.00', 'Pymt_Date': '17-12-2026'}]
        self.assertTrue(_compare_icici_rows(expected, bank, date(2026, 12, 17))['matches'])
