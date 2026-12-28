import logging
import os
import requests

logger = logging.getLogger(__name__)

PAYSTACK_BASE = "https://api.paystack.co"

FALLBACK_NG_BANKS = [
    {"name": "Access Bank", "code": "044"},
    {"name": "Guaranty Trust Bank (GTBank)", "code": "058"},
    {"name": "First Bank of Nigeria", "code": "011"},
    {"name": "United Bank for Africa (UBA)", "code": "033"},
    {"name": "Zenith Bank", "code": "057"},
    {"name": "Kuda Bank", "code": "50211"},
    {"name": "OPay", "code": "999992"},
    {"name": "PalmPay", "code": "999991"},
]


def _secret_key() -> str:
    return os.getenv("PAYSTACK_SECRET_KEY", "").strip()


def _headers(secret_key: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {secret_key}",
        "Content-Type": "application/json",
    }


def list_nigerian_banks() -> list[dict]:
    """Fetch supported Nigerian banks from Paystack, falling back cleanly if key is unset."""
    key = _secret_key()
    if not key:
        return FALLBACK_NG_BANKS

    try:
        resp = requests.get(
            f"{PAYSTACK_BASE}/bank?country=nigeria&perPage=100",
            headers=_headers(key),
            timeout=10,
        )
        data = resp.json() if resp.content else {}
        if resp.ok and data.get("status") and isinstance(data.get("data"), list):
            return [
                {"name": b["name"], "code": str(b["code"])}
                for b in data["data"]
                if b.get("name") and b.get("code")
            ]
    except requests.RequestException:
        logger.warning("Failed to fetch Paystack banks; serving fallback list.")
    return FALLBACK_NG_BANKS


def resolve_bank_account(account_number: str, bank_code: str) -> str | None:
    """Resolve Nigerian NUBAN account holder name via Paystack when secret key is configured."""
    key = _secret_key()
    if not key:
        return None

    try:
        resp = requests.get(
            f"{PAYSTACK_BASE}/bank/resolve",
            params={"account_number": account_number, "bank_code": bank_code},
            headers=_headers(key),
            timeout=10,
        )
        data = resp.json() if resp.content else {}
        if not resp.ok or not data.get("status"):
            raise ValueError(data.get("message") or "Could not verify bank account details.")
        return (data.get("data") or {}).get("account_name")
    except requests.RequestException as exc:
        raise RuntimeError("Unable to reach Paystack for account verification.") from exc


def create_transfer_recipient(
    *,
    name: str,
    account_number: str,
    bank_code: str,
) -> str | None:
    """Create a Paystack NUBAN transfer recipient when PAYSTACK_SECRET_KEY is configured."""
    key = _secret_key()
    if not key:
        return None

    try:
        resp = requests.post(
            f"{PAYSTACK_BASE}/transferrecipient",
            headers=_headers(key),
            json={
                "type": "nuban",
                "name": name,
                "account_number": account_number,
                "bank_code": bank_code,
                "currency": "NGN",
            },
            timeout=10,
        )
        data = resp.json() if resp.content else {}
        if not resp.ok or not data.get("status"):
            raise ValueError(data.get("message") or "Could not create Paystack recipient.")
        return (data.get("data") or {}).get("recipient_code")
    except requests.RequestException as exc:
        raise RuntimeError("Unable to reach Paystack for transfer recipient.") from exc


def initiate_transfer(
    *,
    amount_ngn: int,
    recipient_code: str | None,
    reference: str,
    reason: str,
) -> dict:
    """Initiate a Paystack NGN transfer when configured; otherwise queue locally in dev mode."""
    key = _secret_key()
    if not key or not recipient_code:
        return {"transferCode": None, "status": "processing"}

    try:
        resp = requests.post(
            f"{PAYSTACK_BASE}/transfer",
            headers=_headers(key),
            json={
                "source": "balance",
                "amount": amount_ngn * 100,
                "recipient": recipient_code,
                "reference": reference,
                "reason": reason,
                "currency": "NGN",
            },
            timeout=12,
        )
        data = resp.json() if resp.content else {}
        if not resp.ok or not data.get("status"):
            raise ValueError(data.get("message") or "Paystack transfer could not be initiated.")
        tx_data = data.get("data") or {}
        return {
            "transferCode": tx_data.get("transfer_code"),
            "status": "processing",
        }
    except requests.RequestException as exc:
        raise RuntimeError("Unable to reach Paystack for payout.") from exc


def calculate_paystack_transfer_fee(amount_ngn: int) -> int:
    """Official Paystack Nigeria NGN bank transfer fee tiers (covered by rider)."""
    if amount_ngn <= 5000:
        return 10
    if amount_ngn <= 50000:
        return 25
    return 50


def verify_transfer(reference: str) -> dict | None:
    """Verify a Paystack transfer status by reference via GET /transfer/verify/:reference."""
    key = _secret_key()
    if not key:
        return None
    try:
        resp = requests.get(
            f"{PAYSTACK_BASE}/transfer/verify/{reference}",
            headers=_headers(key),
            timeout=10,
        )
        data = resp.json() if resp.content else {}
        if not resp.ok or not data.get("status"):
            return None
        return data.get("data") or None
    except requests.RequestException:
        logger.warning("Unable to reach Paystack to verify transfer %s", reference)
        return None


def verify_transaction(reference: str) -> dict | None:
    """Verify a Paystack order payment by reference via GET /transaction/verify/:reference."""
    key = _secret_key()
    if not key:
        return None
    try:
        resp = requests.get(
            f"{PAYSTACK_BASE}/transaction/verify/{reference}",
            headers=_headers(key),
            timeout=10,
        )
        data = resp.json() if resp.content else {}
        if not resp.ok or not data.get("status"):
            return None
        return data.get("data") or None
    except requests.RequestException:
        logger.warning("Unable to reach Paystack to verify transaction %s", reference)
        return None

