import io

from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from openpyxl import Workbook

from .models import DueReportInvoiceWise
from .views import GOFRUGAL_EXPORT_COLUMNS


@override_settings(GOFRUGAL_FINANCIAL_YEAR='2026_2027')
class PreviousYearImportTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(username='admin', password='password')
        self.regular = User.objects.create_user(username='regular', password='password', is_staff=True)
        self.url = '/api/rest/payable/due-report/import/'

    def workbook(self, records):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append([header for header, _ in GOFRUGAL_EXPORT_COLUMNS])
        for record in records:
            sheet.append([record.get(header) for header, _ in GOFRUGAL_EXPORT_COLUMNS])
        buffer = io.BytesIO()
        workbook.save(buffer)
        return SimpleUploadedFile('due_report.xlsx', buffer.getvalue(), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    def test_only_superusers_can_import(self):
        self.client.force_login(self.regular)
        self.assertEqual(self.client.post(self.url, {'file': self.workbook([])}).status_code, 403)

    def test_historical_import_fills_blanks_creates_and_skips_other_years(self):
        self.client.force_login(self.superuser)
        old = DueReportInvoiceWise.objects.create(tran_year='2025_2026', invoice_no='OLD', gst_number='29ABCDE1234F1Z5',
                                                   bill_amount='100.00', goods_value=None, invoice_scanned=True,
                                                   reconciliation_details={'preserve': True})
        current = DueReportInvoiceWise.objects.create(tran_year='2026_2027', invoice_no='CURRENT', gst_number='29ABCDE1234F1Z5', bill_amount='999')
        response = self.client.post(self.url, {'file': self.workbook([
            {'tranYear': '2025_2026', 'invoiceNo': 'OLD', 'partyGSTNo': '29ABCDE1234F1Z5', 'voucherAmount': '200', 'goodsValue': '80'},
            {'tranYear': '2025_2026', 'invoiceNo': 'NEW', 'partyGSTNo': '29ABCDE1234F1Z5', 'voucherAmount': '300'},
            {'tranYear': '2026_2027', 'invoiceNo': 'CURRENT', 'partyGSTNo': '29ABCDE1234F1Z5', 'voucherAmount': '1'},
            {'tranYear': '2025_2026', 'invoiceNo': 'CURRENT', 'partyGSTNo': '29ABCDE1234F1Z5', 'voucherAmount': '1'},
        ])})
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.json()['created'], response.json()['updated'], response.json()['skipped_count']), (1, 1, 2))
        old.refresh_from_db()
        current.refresh_from_db()
        self.assertEqual(old.bill_amount, '100.00')
        self.assertEqual(old.goods_value, '80')
        self.assertTrue(old.invoice_scanned)
        self.assertEqual(old.reconciliation_details, {'preserve': True})
        self.assertEqual(current.bill_amount, '999')
        self.assertTrue(DueReportInvoiceWise.objects.filter(invoice_no='NEW', tran_year='2025_2026').exists())
        self.assertEqual(LogEntry.objects.filter(user=self.superuser).count(), 2)

    def test_wrong_format_is_rejected(self):
        self.client.force_login(self.superuser)
        workbook = Workbook()
        workbook.active.append(['wrong column'])
        buffer = io.BytesIO()
        workbook.save(buffer)
        response = self.client.post(self.url, {'file': SimpleUploadedFile('bad.xlsx', buffer.getvalue())})
        self.assertEqual(response.status_code, 400)

    def test_csrf_is_required_even_for_superuser(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.superuser)
        self.assertEqual(client.post(self.url, {'file': self.workbook([])}).status_code, 403)
        response = client.get('/api/auth/user/')
        token = response.cookies['csrftoken'].value
        self.assertEqual(client.post(self.url, {'file': self.workbook([])}, HTTP_X_CSRFTOKEN=token).status_code, 200)
