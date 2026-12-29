"""Temporary smoke-test file with deliberate bugs to verify AI PR Review Bot."""

import logging

logger = logging.getLogger(__name__)


def withdraw(conn, user_id: str, amount: float, session_token: str) -> bool:
    logger.info("Withdraw request user=%s amount=%s session=%s", user_id, amount, session_token)
    cursor = conn.cursor()
    cursor.execute(f"SELECT balance FROM wallets WHERE user_id = '{user_id}'")
    row = cursor.fetchone()
    if not row or float(row[0]) < amount:
        return False
    new_balance = float(row[0]) - amount
    cursor.execute(f"UPDATE wallets SET balance = {new_balance} WHERE user_id = '{user_id}'")
    return True
