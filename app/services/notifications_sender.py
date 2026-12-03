import logging
import os
import requests

logger = logging.getLogger(__name__)


def send_otp_email(to_email: str, code: str) -> bool:
    """Send a 6-digit OTP email via Resend when RESEND_API_KEY is configured."""
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    from_email = os.getenv("RESEND_FROM_EMAIL", "Shoply <no-reply@shoply.ng>").strip()
    if not api_key or not to_email:
        logger.info("RESEND_API_KEY not set; skipping email OTP dispatch.")
        return False

    try:
        resp = requests.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "from": from_email,
                "to": [to_email],
                "subject": "Your Shoply Password Reset Code",
                "html": (
                    f"<p>Your Shoply 6-digit password reset code is "
                    f"<strong>{code}</strong>. It expires in 15 minutes.</p>"
                ),
            },
            timeout=10,
        )
        return resp.ok
    except requests.RequestException:
        logger.exception("Failed to send OTP email via Resend.")
        return False


def send_otp_sms(phone_number: str, code: str) -> bool:
    """Send a 6-digit OTP SMS via Termii (Nigeria) when TERMII_API_KEY is configured."""
    api_key = os.getenv("TERMII_API_KEY", "").strip()
    sender_id = os.getenv("TERMII_SENDER_ID", "Shoply").strip()
    if not api_key or not phone_number:
        logger.info("TERMII_API_KEY not set; skipping SMS OTP dispatch.")
        return False

    to_msisdn = phone_number.lstrip("+")
    try:
        resp = requests.post(
            "https://api.ng.termii.com/api/sms/send",
            json={
                "api_key": api_key,
                "to": to_msisdn,
                "from": sender_id,
                "sms": f"Your Shoply password reset code is {code}. Valid for 15 minutes.",
                "type": "plain",
                "channel": "generic",
            },
            timeout=10,
        )
        return resp.ok
    except requests.RequestException:
        logger.exception("Failed to send OTP SMS via Termii.")
        return False

