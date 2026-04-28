"""
Asterisk AMI (Manager Interface) Client
Handles call origination and status queries via AMI protocol.
"""
import asyncio
import logging
import socket
from typing import Optional

log = logging.getLogger("asterisk_ami")


class AsteriskAMI:
    """Minimal async AMI client for OTP call origination."""

    def __init__(self, host: str, port: int, username: str, secret: str):
        self.host = host
        self.port = port
        self.username = username
        self.secret = secret

    async def originate(
        self,
        channel: str,
        context: str,
        exten: str,
        priority: int = 1,
        timeout: int = 30000,
        variables: dict = None,
        action_id: str = None,
    ) -> dict:
        """
        Send AMI Originate action to Asterisk.

        Returns dict with AMI response.
        Raises ConnectionError if AMI is unreachable.
        """
        variables = variables or {}
        action_id = action_id or f"otp-{exten}-{asyncio.get_event_loop().time():.0f}"

        # Build AMI message
        lines = [
            "Action: Originate",
            f"ActionID: {action_id}",
            f"Channel: {channel}",
            f"Context: {context}",
            f"Exten: {exten}",
            f"Priority: {priority}",
            f"Timeout: {timeout}",
            "Async: true",
        ]

        if variables:
            var_str = ",".join(f"{k}={v}" for k, v in variables.items())
            lines.append(f"Variable: {var_str}")

        lines.append("")  # Blank line terminates the action
        message = "\r\n".join(lines) + "\r\n"

        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port),
                timeout=5.0,
            )

            # Read banner
            await reader.readline()

            # Login
            login_msg = (
                f"Action: Login\r\n"
                f"Username: {self.username}\r\n"
                f"Secret: {self.secret}\r\n\r\n"
            )
            writer.write(login_msg.encode())
            await writer.drain()

            # Read login response
            login_resp = await asyncio.wait_for(reader.read(512), timeout=5.0)
            if b"Success" not in login_resp:
                raise PermissionError(f"AMI login failed: {login_resp.decode()!r}")

            # Send Originate
            writer.write(message.encode())
            await writer.drain()

            # Read response
            resp_raw = await asyncio.wait_for(reader.read(1024), timeout=5.0)
            resp_text = resp_raw.decode(errors="replace")

            # Logoff
            writer.write(b"Action: Logoff\r\n\r\n")
            await writer.drain()
            writer.close()
            await writer.wait_closed()

            log.info(f"AMI Originate sent | channel={channel} | ActionID={action_id}")
            return {"action_id": action_id, "response": resp_text}

        except asyncio.TimeoutError:
            raise ConnectionError(f"AMI connection timeout to {self.host}:{self.port}")
        except Exception as e:
            log.error(f"AMI Originate failed: {e}")
            raise


# Singleton AMI client — initialized from settings on first use
_ami_client: Optional[AsteriskAMI] = None


def get_ami_client() -> AsteriskAMI:
    global _ami_client
    if _ami_client is None:
        from config.settings import settings
        _ami_client = AsteriskAMI(
            host=settings.AMI_HOST,
            port=settings.AMI_PORT,
            username=settings.AMI_USERNAME,
            secret=settings.AMI_SECRET,
        )
    return _ami_client


async def originate_otp_call(
    msisdn: str,
    otp_code: str,
    call_uuid: str,
    lang_code: str,
    sound_dir: str,
    greeting_file: str = "",
    attempt: int = 1,
) -> dict:
    """
    Originate a voice OTP call via Asterisk AMI.

    Variables passed to dialplan:
      OTP_CODE, LANG_CODE, SOUND_DIR, GREETING, CALL_UUID, CALL_ATTEMPT
    """
    from config.settings import settings

    channel = f"SIP/{msisdn}@{settings.SIP_TRUNK}"
    timeout_ms = settings.RING_TIMEOUT * 1000

    ami = get_ami_client()
    result = await ami.originate(
        channel=channel,
        context="otp_playback",
        exten=msisdn,
        priority=1,
        timeout=timeout_ms,
        action_id=call_uuid,
        variables={
            "OTP_CODE":     otp_code,
            "LANG_CODE":    lang_code,
            "SOUND_DIR":    sound_dir,
            "GREETING":     greeting_file,
            "CALL_UUID":    call_uuid,
            "CALL_ATTEMPT": str(attempt),
        },
    )

    # Log call initiation in DB
    try:
        await _log_call_initiated(msisdn, otp_code, call_uuid, lang_code, attempt)
    except Exception as e:
        log.error(f"Failed to log call initiation: {e}")

    return result


async def _log_call_initiated(
    msisdn: str,
    otp_code: str,
    call_uuid: str,
    lang_code: str,
    attempt: int,
) -> None:
    from database import get_db_connection
    # Extract country prefix (first 1-4 digits after +)
    prefix = ""
    if msisdn.startswith("+"):
        for length in [4, 3, 2, 1]:
            prefix = msisdn[:length + 1]
            break

    async with get_db_connection() as conn:
        await conn.execute(
            """
            INSERT INTO call_logs
              (call_uuid, otp_request_id, msisdn, otp_code,
               country_prefix, language_code, attempt_number, dial_status)
            VALUES ($1, $2, $3, $4, $5, $6, $7, 'INITIATED')
            ON CONFLICT (call_uuid) DO NOTHING
            """,
            call_uuid, call_uuid, msisdn, otp_code,
            prefix, lang_code, attempt,
        )
