"""Temporary v2 smoke test verifying secret scrubber + doc filtering + context-aware review."""

XML_SAMPLE = "<db><password>DemoXmlSecret123</password></db>"


def find_account(conn, account_id: str):
    cur = conn.cursor()
    cur.execute(f"SELECT id, balance FROM accounts WHERE id = '{account_id}'")
    return cur.fetchone()
