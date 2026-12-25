import re
import socket
import sqlite3
import time
from datetime import datetime

# --- Configuration ---
DB_NAME = "ospf_monitoring.db"
LISTEN_IP = "0.0.0.0"      # Receives Syslog on all interfaces (including 192.168.100.1)
SYSLOG_PORT = 514          # Standard Syslog UDP port
DURATION_HOURS = 3         # Total runtime in hours

# Map known router IPs to router names
ROUTER_MAP = {
    "1.1.1.1": "R1",
    "192.168.100.2": "R1",
    "10.0.12.1": "R1",
    "2.2.2.2": "R2",
    "10.0.12.2": "R2",
    "3.3.3.3": "R3",
    "10.0.13.2": "R3",
    "4.4.4.4": "R4",
    "10.0.24.2": "R4",
    "5.5.5.5": "R5",
    "10.0.100.5": "R5",
    "6.6.6.6": "R6",
    "10.0.100.6": "R6",
    "7.7.7.7": "R7",
    "10.0.37.2": "R7",
    "8.8.8.8": "R8",
    "10.0.78.2": "R8",
    "9.9.9.9": "R9",
    "10.0.79.1": "R9",
}

# Cisco Syslog pattern: e.g. %LINK-5-CHANGED: ...
CISCO_MSG_PATTERN = re.compile(r"%([A-Z0-9_]+)-([0-7])-([A-Z0-9_]+):\s*(.*)")

# Syslog severity levels mapping
SEVERITY_MAP = {
    "0": "EMERGENCY",
    "1": "ALERT",
    "2": "CRITICAL",
    "3": "ERROR",
    "4": "WARNING",
    "5": "NOTICE",
    "6": "INFO",
    "7": "DEBUG",
}


def get_connection():
    conn = sqlite3.connect(DB_NAME, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db():
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS syslog_logs (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            router_ip TEXT NOT NULL,
            router_id TEXT NOT NULL,
            facility TEXT,
            severity TEXT,
            mnemonic TEXT,
            event_type TEXT NOT NULL,
            message TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def classify_event(facility, mnemonic, message):
    """Classify incoming Cisco Syslog message into the required project categories."""
    msg_lower = message.lower()

    # 1. Interface Shutdown
    if facility in ("LINK", "LINEPROTO") and (
        "administratively down" in msg_lower or "changed state to down" in msg_lower
    ):
        return "Interface Shutdown"

    # 2. Interface Recovery
    if facility in ("LINK", "LINEPROTO") and "changed state to up" in msg_lower:
        return "Interface Recovery"

    # 3. OSPF Neighbor Change
    if facility == "OSPF" and mnemonic == "ADJCHG":
        return "OSPF Neighbor Change"

    # 4. OSPF Configuration Change (via archive cfglog)
    if facility == "PARSER" and mnemonic == "CFGLOG_LOGGEDCMD":
        if "ospf" in msg_lower or "ip ospf cost" in msg_lower:
            return "OSPF Configuration Change"
        if "description" in msg_lower or "ip address" in msg_lower:
            return "Interface Configuration Change"
        return "Configuration Change"

    # 5. General Configuration Change fallback (if archive logging is not enabled)
    if facility == "SYS" and mnemonic == "CONFIG_I":
        return "Configuration Change"

    return "Other"


def parse_syslog(raw_text):
    """Extract facility, severity, mnemonic, event_type, and message from raw syslog."""
    match = CISCO_MSG_PATTERN.search(raw_text)
    if match:
        facility = match.group(1)
        sev_num = match.group(2)
        mnemonic = match.group(3)
        msg_body = match.group(4).strip()
        severity = SEVERITY_MAP.get(sev_num, sev_num)
        event_type = classify_event(facility, mnemonic, msg_body)
        return facility, severity, mnemonic, event_type, raw_text.strip()

    return None, None, None, "Other", raw_text.strip()


def save_syslog(router_ip, facility, severity, mnemonic, event_type, message):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    router_id = ROUTER_MAP.get(router_ip, router_ip)

    conn = get_connection()
    conn.execute("""
        INSERT INTO syslog_logs
        (timestamp, router_ip, router_id, facility, severity, mnemonic, event_type, message)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (ts, router_ip, router_id, facility, severity, mnemonic, event_type, message))
    conn.commit()
    conn.close()

    print(f"[{ts}] {router_id} ({router_ip}) | {event_type} | {message}")


def main():
    init_db()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.settimeout(1.0)  # Allows clean Ctrl+C interruption on Windows

    try:
        sock.bind((LISTEN_IP, SYSLOG_PORT))
    except OSError as e:
        print(f"[ERROR] Could not bind to UDP {LISTEN_IP}:{SYSLOG_PORT} -> {e}")
        print("Make sure no other Syslog server is using port 514.")
        return

    end_time = time.time() + (DURATION_HOURS * 3600)
    print(f"Syslog collector listening on UDP {LISTEN_IP}:{SYSLOG_PORT} for {DURATION_HOURS} hour(s)...")
    print("Press Ctrl+C to stop.\n")

    try:
        while time.time() < end_time:
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue

            router_ip = addr[0]
            raw_text = data.decode("utf-8", errors="ignore").strip()
            if not raw_text:
                continue

            facility, severity, mnemonic, event_type, clean_msg = parse_syslog(raw_text)
            save_syslog(router_ip, facility, severity, mnemonic, event_type, clean_msg)

        print("Syslog monitoring completed successfully.")
    except KeyboardInterrupt:
        print("\nSyslog monitoring stopped by user.")
    finally:
        sock.close()


if __name__ == "__main__":
    main()