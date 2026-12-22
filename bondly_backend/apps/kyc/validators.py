"""Shared KYC identity and bank-detail validation helpers."""

import re

AADHAR_LAST4_RE = re.compile(r'^\d{4}$')
PAN_RE = re.compile(r'^[A-Z]{5}[0-9]{4}[A-Z]$')
BANK_ACCOUNT_NUMBER_RE = re.compile(r'^\d{9,18}$')
BANK_ACCOUNT_LAST4_RE = re.compile(r'^\d{4}$')
IFSC_RE = re.compile(r'^[A-Z]{4}0[A-Z0-9]{6}$')
UPI_RE = re.compile(r'^[A-Za-z0-9._\-]{2,64}@[A-Za-z]{2,20}$')
PHONE_RE = re.compile(r'^\+?[0-9]{10,15}$')
ACCOUNT_HOLDER_RE = re.compile(r"^(?=.*[A-Za-z].*[A-Za-z])[A-Za-z][A-Za-z .'\-]{1,119}$")


def normalize_spaces(value) -> str:
    """Trim surrounding whitespace and collapse internal runs to single spaces."""
    return re.sub(r'\s+', ' ', str(value or '').strip())


def clean_compact(value) -> str:
    """Remove all whitespace from an identifier string."""
    if value is None:
        return ''
    return re.sub(r'\s+', '', str(value))


def is_valid_account_holder_name(value) -> bool:
    cleaned = normalize_spaces(value)
    return bool(cleaned and ACCOUNT_HOLDER_RE.fullmatch(cleaned))


def is_valid_bank_name(value) -> bool:
    cleaned = normalize_spaces(value)
    return len(cleaned) >= 2


def is_valid_ifsc(value) -> bool:
    return bool(IFSC_RE.fullmatch(clean_compact(value).upper()))


def is_valid_bank_account_last4(value) -> bool:
    return bool(BANK_ACCOUNT_LAST4_RE.fullmatch(clean_compact(value)))


def is_valid_upi(value) -> bool:
    cleaned = str(value or '').strip()
    return not cleaned or bool(UPI_RE.fullmatch(cleaned))


def is_kyc_bank_details_valid(kyc) -> bool:
    """Return True iff all mandatory payout bank details exist and are valid."""
    return (
        is_valid_account_holder_name(getattr(kyc, 'account_holder_name', ''))
        and is_valid_bank_name(getattr(kyc, 'bank_name', ''))
        and is_valid_bank_account_last4(getattr(kyc, 'bank_account_last4', ''))
        and is_valid_ifsc(getattr(kyc, 'ifsc_code', ''))
        and is_valid_upi(getattr(kyc, 'upi_id', ''))
    )


def masked_bank_details(kyc) -> dict:
    """Return normalized, masked payout bank details for a validated KycRequest."""
    return {
        'account_holder_name': normalize_spaces(kyc.account_holder_name),
        'bank_name': normalize_spaces(kyc.bank_name),
        'bank_account_last4': clean_compact(kyc.bank_account_last4),
        'ifsc_code': clean_compact(kyc.ifsc_code).upper(),
        'upi_id': str(kyc.upi_id or '').strip(),
    }
