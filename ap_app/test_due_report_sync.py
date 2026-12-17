from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, SimpleTestCase, override_settings

from .models import DueReportInvoiceWise
from .tasks import call_getbills_api, current_financial_year, sync_bills_from_gofrugal


class FinancialYearConfigurationTests(SimpleTestCase):
    @override_settings(GOFRUGAL_FINANCIAL_YEAR='2025_2026')
    def test_configured_financial_year_is_used(self):
        self.assertEqual(current_financial_year(), '2025_2026')

    @override_settings(GOFRUGAL_FINANCIAL_YEAR='2025_2027')
    def test_invalid_financial_year_is_rejected(self):
        with self.assertRaises(ValueError):
            current_financial_year()

    @override_settings(EXTERNAL_GETBILLS_URL='https://example.com/getbills?finYear=2020_2021&branch=1')
    @patch('ap_app.tasks.requests.get')
    def test_url_financial_year_is_replaced(self, get):
        get.return_value.status_code = 200
        get.return_value.json.return_value = {'data': []}
        call_getbills_api('2025_2026')
        self.assertEqual(get.call_args.args[0], 'https://example.com/getbills?branch=1')
        self.assertEqual(get.call_args.kwargs['params'], {'finYear': '2025_2026'})


class DueReportSynchronizationTests(TestCase):
    @patch('ap_app.tasks.call_getbills_api')
    def test_existing_rows_are_untouched_and_new_rows_are_created(self, getbills):
        existing = DueReportInvoiceWise.objects.create(
            tran_year='2026_2027',
            invoice_no='INV-1',
            gst_number='29ABCDE1234F1Z5',
            bill_amount='100',
            is_acknowledged=True,
            payment_reference_number='HO-123',
        )
        stale_same_year = DueReportInvoiceWise.objects.create(
            tran_year='2026_2027',
            invoice_no='STALE-1',
            gst_number='29ABCDE1234F1Z5',
        )
        other_year = DueReportInvoiceWise.objects.create(
            tran_year='2025_2026',
            invoice_no='OLD-1',
            gst_number='29ABCDE1234F1Z5',
        )
        payload = {
            'status': 'success',
            'data': [{
                'tranYear': '2026_2027',
                'invoiceNo': 'INV-1',
                'partyGSTNo': '29ABCDE1234F1Z5',
                'voucherAmount': 250,
            }, {
                'tranYear': '2026_2027',
                'invoiceNo': 'INV-NEW',
                'partyGSTNo': '29ABCDE1234F1Z5',
                'voucherAmount': 400,
            }, {
                'tranYear': '2026_2027',
                'invoiceNo': 'INV-1',
                'partyGSTNo': '29OTHER1234F1Z5',
                'voucherAmount': 500,
            }],
        }
        getbills.return_value = (payload, payload['data'])

        response, row_count = sync_bills_from_gofrugal('2026_2027')

        existing.refresh_from_db()
        self.assertEqual(response, payload)
        self.assertEqual(row_count, 3)
        self.assertEqual(existing.bill_amount, '100')
        self.assertTrue(existing.is_acknowledged)
        self.assertEqual(existing.payment_reference_number, 'HO-123')
        self.assertEqual(DueReportInvoiceWise.objects.get(invoice_no='INV-NEW').bill_amount, '400')
        self.assertTrue(DueReportInvoiceWise.objects.filter(invoice_no='INV-1', gst_number='29OTHER1234F1Z5').exists())
        self.assertTrue(DueReportInvoiceWise.objects.filter(pk=stale_same_year.pk).exists())
        self.assertTrue(DueReportInvoiceWise.objects.filter(pk=other_year.pk).exists())

    @patch('ap_app.tasks.call_getbills_api')
    def test_empty_response_keeps_existing_invoices(self, getbills):
        existing = DueReportInvoiceWise.objects.create(
            tran_year='2026_2027', invoice_no='INV-KEEP', gst_number='29ABCDE1234F1Z5',
            invoice_scanned=True, is_acknowledged=True, payment_reference_number='HO-123',
        )
        payload = {'status': 'success', 'message': 'success', 'data': []}
        getbills.return_value = (payload, [])

        self.assertEqual(sync_bills_from_gofrugal('2026_2027'), (payload, 0))
        existing.refresh_from_db()
        self.assertTrue(existing.invoice_scanned)
        self.assertTrue(existing.is_acknowledged)
        self.assertEqual(existing.payment_reference_number, 'HO-123')

    def test_beat_schedule_uses_environment_backed_interval(self):
        schedule = settings.CELERY_BEAT_SCHEDULE['sync-due-reports']
        self.assertEqual(schedule['task'], 'ap_app.tasks.sync_due_reports_task')
        self.assertEqual(schedule['schedule'], settings.DUE_REPORT_SYNC_INTERVAL_SECONDS)
