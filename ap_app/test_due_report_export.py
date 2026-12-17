import io

from django.contrib.auth.models import User
from django.test import TestCase
from openpyxl import load_workbook

from .models import DueReportInvoiceWise


class DueReportExportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='export-user', password='test-password')
        self.url = '/api/rest/payable/due-report/export/'

    def test_requires_authentication(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)

    def test_exports_every_row_without_workflow_columns(self):
        self.client.force_login(self.user)
        DueReportInvoiceWise.objects.bulk_create([
            DueReportInvoiceWise(invoice_no=f'INV-{number}', gst_number='29ABCDE1234F1Z5',
                                 supplier_name='=example', payable='123.45',
                                 invoice_scanned=True, reconciliation_details={'message': 'private'})
            for number in range(105)
        ])

        response = self.client.get(self.url, {'page': 1, 'status': 'NOT_SCANNED'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response['Content-Disposition'])
        rows = list(load_workbook(io.BytesIO(response.content), data_only=False).active.iter_rows())
        headers = [cell.value for cell in rows[0]]
        self.assertEqual(len(rows), 106)
        self.assertIn('invoiceNo', headers)
        self.assertIn('payable', headers)
        self.assertNotIn('reconciliation_details', headers)
        self.assertNotIn('invoice_scanned', headers)
        supplier = rows[1][headers.index('partyName')]
        self.assertEqual(supplier.value, '=example')
        self.assertEqual(supplier.data_type, 's')
        self.assertEqual(rows[1][headers.index('payable')].value, '123.45')

    def test_empty_report_has_headers(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        rows = list(load_workbook(io.BytesIO(response.content)).active.values)
        self.assertEqual(len(rows), 1)
        self.assertIn('invoiceNo', rows[0])
