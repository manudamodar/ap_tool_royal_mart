import csv
import io
import re
from collections import defaultdict, deque
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

from .payment_file_service import build_payment_file_rows, payment_mode_for_ifsc


def _header(value):
    return re.sub(r'[^a-z0-9]+', '', str(value or '').lower())


def _text(value):
    return re.sub(r'[^A-Z0-9]+', '', str(value or '').upper())


def _amount(value):
    try:
        return Decimal(re.sub(r'[^0-9.\-]', '', str(value or '0'))).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError):
        return Decimal('0.00')


def _read_rows(uploaded_file):
    name = (uploaded_file.name or '').lower()
    uploaded_file.seek(0)
    if name.endswith('.csv'):
        return list(csv.DictReader(io.StringIO(uploaded_file.read().decode('utf-8-sig'))))
    if name.endswith(('.xlsx', '.xls', '.xlsm')):
        uploaded_file.seek(0)
        return pd.read_excel(uploaded_file, dtype=object).fillna('').to_dict(orient='records')
    raise ValueError('Upload a CSV or Excel bank portal file.')


def _value(row, aliases):
    normalized = {_header(key): value for key, value in row.items()}
    for alias in aliases:
        if _header(alias) in normalized:
            return normalized[_header(alias)]
    return None


def _string(value):
    return str(value if value is not None else '').strip().casefold()


def _account(value):
    result = re.sub(r'\s+', '', str(value if value is not None else ''))
    return re.sub(r'\.0+$', '', result)


def _beneficiary(value, strip_gstin=False):
    name = str(value if value is not None else '').strip()
    if strip_gstin:
        name = re.sub(r'\s+\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]\s*$', '', name, flags=re.IGNORECASE)
    return name.strip().casefold()


def _decimal_amount(value):
    try:
        result = Decimal(str(value if value is not None else '').strip().replace(',', ''))
        return result.quantize(Decimal('0.01')) if result.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def _date(value):
    if isinstance(value, (datetime, date)):
        return value.date() if isinstance(value, datetime) else value
    raw = str(value if value is not None else '').strip()
    for fmt in ('%d-%m-%Y', '%Y-%m-%d', '%d/%m/%Y', '%Y/%m/%d', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass
    return None


ICICI_FIELDS = ('product_type', 'mode', 'beneficiary_name', 'account_number', 'ifsc', 'amount', 'date')
ICICI_REQUIRED_HEADERS = {
    'product_type': ('Pymt_Prod_Type_Code',),
    'mode': ('Pymt_Mode',),
    'beneficiary_name': ('Beneficiary Name', 'BNF_NAME'),
    'account_number': ('Beneficiary Account No', 'BENE_ACC_NO'),
    'ifsc': ('Bene_IFSC_Code', 'BENE_IFSC'),
    'amount': ('Amount',),
    'date': ('Pymt_Date',),
}


def _icici_bank_row(row):
    get = lambda field: _value(row, ICICI_REQUIRED_HEADERS[field])
    return {
        'product_type': _string(get('product_type')),
        'mode': _string(get('mode')),
        'beneficiary_name': _beneficiary(get('beneficiary_name'), strip_gstin=_value(row, ['Beneficiary Name']) is None),
        'account_number': _account(get('account_number')),
        'ifsc': _string(get('ifsc')),
        'amount': _decimal_amount(get('amount')),
        'date': _date(get('date')),
    }


def _icici_expected_row(row, payment_date):
    return {
        'product_type': 'pab_vendor', 'mode': _string(payment_mode_for_ifsc('ICICI', row.get('ifsc_code'))),
        'beneficiary_name': _beneficiary(row.get('bnf_name') or row.get('supplier_name'), strip_gstin=True),
        'account_number': _account(row.get('account_number')),
        'ifsc': _string(row.get('ifsc_code')),
        'amount': _decimal_amount(row.get('amount')),
        'date': _date(payment_date),
    }


def _key(row, fields):
    values = tuple(row[field] for field in fields)
    return values if all(value is not None and value != '' for value in values) else None


def _serial_value(value):
    if isinstance(value, date):
        return value.strftime('%d-%m-%Y')
    return str(value) if value is not None else None


def _compare_icici_rows(expected, actual, payment_date):
    normalized_expected = [_icici_expected_row(row, payment_date) for row in expected]
    normalized_actual = [_icici_bank_row(row) for row in actual]
    available = defaultdict(deque)
    for index, row in enumerate(normalized_actual):
        key = _key(row, ICICI_FIELDS)
        if key is not None:
            available[key].append(index)
    consumed = set()
    results = [None] * len(expected)
    for index, row in enumerate(normalized_expected):
        key = _key(row, ICICI_FIELDS)
        if key is not None and available[key]:
            bank_index = available[key].popleft()
            consumed.add(bank_index)
            results[index] = {'invoice_id': expected[index].get('id'), 'invoice_no': expected[index].get('invoice_no'), 'bank_row': bank_index + 2, 'status': 'MATCHED', 'differences': {}}

    anchor = ('product_type', 'mode', 'account_number', 'ifsc', 'date')
    for index, row in enumerate(normalized_expected):
        if results[index] is not None:
            continue
        key = _key(row, anchor)
        candidates = [bank_index for bank_index, bank_row in enumerate(normalized_actual)
                      if bank_index not in consumed and key is not None and _key(bank_row, anchor) == key
                      and _key(bank_row, ('beneficiary_name', 'amount')) is not None
                      and _key(row, ('beneficiary_name', 'amount')) is not None]
        if candidates:
            bank_index = min(candidates, key=lambda i: sum(row[field] != normalized_actual[i][field] for field in ('beneficiary_name', 'amount')))
            consumed.add(bank_index)
            differences = {field: {'expected': _serial_value(row[field]), 'bank': _serial_value(normalized_actual[bank_index][field])}
                           for field in ('beneficiary_name', 'amount') if row[field] != normalized_actual[bank_index][field]}
            results[index] = {'invoice_id': expected[index].get('id'), 'invoice_no': expected[index].get('invoice_no'), 'bank_row': bank_index + 2, 'status': 'PARTIAL_MATCH', 'differences': differences}
        else:
            results[index] = {'invoice_id': expected[index].get('id'), 'invoice_no': expected[index].get('invoice_no'), 'bank_row': None, 'status': 'MISSING', 'differences': {}}
    unexpected = [index + 2 for index in range(len(actual)) if index not in consumed]
    return {
        'matches': all(item['status'] == 'MATCHED' for item in results) and not unexpected,
        'expected_rows': len(expected), 'uploaded_rows': len(actual),
        'matched_rows': sum(item['status'] == 'MATCHED' for item in results),
        'partial_rows': sum(item['status'] == 'PARTIAL_MATCH' for item in results),
        'missing_rows': sum(item['status'] == 'MISSING' for item in results),
        'unexpected_rows': len(unexpected), 'unexpected_bank_rows': unexpected,
        'row_results': results,
    }


def compare_bank_file(payment_file, uploaded_file):
    expected = build_payment_file_rows(
        payment_file.payment_type,
        list(payment_file.due_report_rows.order_by('id')),
        overrides=payment_file.line_item_overrides or {},
    )
    actual = _read_rows(uploaded_file)

    if payment_file.payment_type == 'ICICI':
        headers = {_header(key) for row in actual for key in row}
        missing_headers = [field for field, aliases in ICICI_REQUIRED_HEADERS.items() if not any(_header(alias) in headers for alias in aliases)]
        if missing_headers:
            raise ValueError('Bank file is missing required ICICI columns: ' + ', '.join(missing_headers))
        # The bank export currently generates PYMT_DATE using today's date.
        return _compare_icici_rows(expected, actual, date.today())

    actual_keys = set()
    for row in actual:
        account = _value(row, ['BENE_ACC_NO', 'BEN.ACCOU', 'beneficiary account', 'account number'])
        amount = _value(row, ['AMOUNT', 'AMT'])
        name = _value(row, ['BNF_NAME', 'BEN.NAME', 'beneficiary name'])
        actual_keys.add((_text(account), _amount(amount), _text(name)))

    # The beneficiary-name column is bank specific. SBI files contain the plain
    # supplier name in BEN.NAME, whereas ICICI files contain the generated
    # supplier-name + GST value in BNF_NAME.
    if payment_file.payment_type == 'SBI':
        expected_name = lambda row: row.get('supplier_name')
    else:
        expected_name = lambda row: row.get('bnf_name') or row.get('supplier_name')

    expected_keys = {
        (_text(row.get('account_number')), _amount(row.get('amount')), _text(expected_name(row)))
        for row in expected
    }
    missing = expected_keys - actual_keys
    unexpected = actual_keys - expected_keys
    return {
        'matches': not missing and not unexpected and len(expected) == len(actual),
        'expected_rows': len(expected),
        'uploaded_rows': len(actual),
        'missing_rows': len(missing),
        'unexpected_rows': len(unexpected),
    }
