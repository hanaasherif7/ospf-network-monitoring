import re
import sqlite3
import time
from datetime import datetime
from netmiko import ConnectHandler

DB_NAME = "ospf_monitoring.db"
INTERVAL_SECONDS = 60
DURATION_HOURS = 3

# GNS3 console ports (from Topology Summary)
CONSOLE_PORTS = {
    "R1": 5075,
    "R2": 5076,
    "R3": 5077,
    "R4": 5078,
    "R5": 5079,
    "R6": 5080,
    "R7": 5081,
    "R8": 5082,
    "R9": 5083,
}

# Internal router interface IPs from the OSPF topology
ROUTER_IPS = {
    "R1": "10.0.12.1",
    "R2": "10.0.12.2",
    "R3": "10.0.13.2",
    "R4": "10.0.24.2",
    "R5": "10.0.100.5",
    "R6": "10.0.100.6",
    "R7": "10.0.37.2",
    "R8": "10.0.78.2",
    "R9": "10.0.79.1",
}

# (source_router, destination_router) pairs covering intra-area and inter-area paths
PING_PAIRS = [
    ("R1", "R2"),
    ("R1", "R3"),
    ("R1", "R4"),
    ("R1", "R5"),
    ("R1", "R6"),
    ("R1", "R7"),
    ("R1", "R8"),
    ("R1", "R9"),
    ("R2", "R5"),
    ("R2", "R6"),
    ("R3", "R8"),
    ("R3", "R9"),
    ("R4", "R7"),
]


def get_connection():
    conn = sqlite3.connect(DB_NAME, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db():
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS icmp_logs (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            source_router TEXT NOT NULL,
            destination TEXT NOT NULL,
            latency_ms REAL,
            packet_loss REAL NOT NULL,
            connectivity_status TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()


def parse_ping(output):
    loss_match = re.search(r"Success rate is (\d+) percent", output)
    if loss_match:
        success_rate = int(loss_match.group(1))
        packet_loss = 100.0 - success_rate
    else:
        success_rate = 0
        packet_loss = 100.0

    rtt_match = re.search(r"round-trip min/avg/max = \d+/(\d+)/\d+ ms", output)
    latency_ms = float(rtt_match.group(1)) if rtt_match else None

    if success_rate == 100:
        status = "UP"
    elif success_rate > 0:
        status = "DEGRADED"
    else:
        status = "DOWN"

    return latency_ms, packet_loss, status


def save_log(src, dst, latency_ms, packet_loss, status):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_connection()
    conn.execute("""
        INSERT INTO icmp_logs
        (timestamp, source_router, destination, latency_ms, packet_loss, connectivity_status)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (ts, src, dst, latency_ms, packet_loss, status))
    conn.commit()
    conn.close()
    lat_str = f"{latency_ms}ms" if latency_ms is not None else "N/A"
    print(f"[{ts}] {src} -> {dst} | latency={lat_str} | loss={packet_loss}% | {status}")


def run_cycle():
    grouped = {}
    for src, dst in PING_PAIRS:
        grouped.setdefault(src, []).append(dst)

    for src, destinations in grouped.items():
        device = {
            "device_type": "cisco_ios_telnet",
            "host": "127.0.0.1",
            "port": CONSOLE_PORTS[src],
            "global_delay_factor": 2,
            "fast_cli": False,
        }
        done = 0  # destinations already saved for this router
        try:
            with ConnectHandler(**device) as conn:
                conn.write_channel("\r\n")
                time.sleep(0.5)
                if conn.check_config_mode():
                    conn.exit_config_mode()
                for dst in destinations:
                    out = conn.clear_buffer()
                    for dst in destinations:
                        out = conn.send_command(
                            f"ping {ROUTER_IPS[dst]} repeat 5",
                            expect_string=rf"{src}#",
                            read_timeout=20
                        )
                    lat, loss, status = parse_ping(out)
                    save_log(src, dst, lat, loss, status)
                    done += 1
        except Exception as e:
            print(f"[ERROR] {src}: {e}")
            for dst in destinations[done:]:
                save_log(src, dst, None, 100.0, "DOWN")


def main():
    init_db()
    end_time = time.time() + (DURATION_HOURS * 3600)
    print(f"Starting ICMP monitoring for {DURATION_HOURS} hour(s)...")
    try:
        while time.time() < end_time:
            start = time.time()
            run_cycle()
            wait = max(0, INTERVAL_SECONDS - (time.time() - start))
            if wait > 0:
                time.sleep(wait)
        print("ICMP monitoring completed successfully.")
    except KeyboardInterrupt:
        print("\nICMP monitoring stopped by user.")


if __name__ == "__main__":
    main()