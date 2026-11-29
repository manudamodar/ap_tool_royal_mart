from django.test import SimpleTestCase

from .tasks import _grounded_tax_summary, _summary_values_in_ocr


class GroundedSummaryTests(SimpleTestCase):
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
