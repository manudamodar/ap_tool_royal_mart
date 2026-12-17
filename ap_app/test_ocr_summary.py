from django.test import SimpleTestCase

from .tasks import _grounded_reordered_tax_summary, _grounded_tax_summary, _invoice_date_from_ocr, _summary_values_in_ocr


class GroundedSummaryTests(SimpleTestCase):
    def test_reordered_tax_table_from_seraphine(self):
        text = '''Invoice Date: 9/4/2026
TAXABLE VALUE
CENTRAL TAX
STATE TAX
TOTAL 2977.23
Roundoff -0.23 Total 2977.0
INTEGRATED TAX
TOTAL TAX AMOUNT
70.89
70.89
2835.47
Total
Tax Amount(in words): One Hundred and Forty Two Rupees Only
Declaration: correct invoice
Amount
67.48
39.93
34.36
141.77
for Vendor'''
        result = _grounded_reordered_tax_summary(text)
        self.assertEqual(result['taxable_value'], '2835.47')
        self.assertEqual(result['total_tax'], '141.77')
        self.assertEqual(result['amount_due'], '2977.0')
        self.assertEqual(result['round_off'], '-0.23')
        self.assertEqual(_invoice_date_from_ocr(text), '2026-04-09')

    def test_reordered_summary_requires_consistent_total(self):
        text = 'TAXABLE VALUE\nCENTRAL TAX\nSTATE TAX\nRoundoff -0.23 Total 5000.0\n70.89\n70.89\n2835.47\nTotal\n'
        self.assertIsNone(_grounded_reordered_tax_summary(text))

    def test_hsn_totals_and_grand_total(self):
        text = '''Total
348 nos
₹ 36,193.83
HSN/SAC
Taxable Value
CGST
SGST/UTGST
Total Tax Amount
741810
20,523.75
Total
34,470.15
861.84
861.84 1,723.68
'''
        result = _grounded_tax_summary(text)
        self.assertEqual(result['taxable_value'], '34470.15')
        self.assertEqual(result['total_tax'], '1723.68')
        self.assertEqual(result['amount_due'], '36193.83')

    def test_rejects_invented_balanced_values(self):
        text = 'Taxable 34,470.15 Tax 1,723.68 Total 36,193.83'
        self.assertFalse(_summary_values_in_ocr({'taxable_value': '20470.15', 'amount_due': '22193.83'}, text))
        self.assertTrue(_summary_values_in_ocr({'taxable_value': '34470.15', 'amount_due': '36193.83'}, text))
