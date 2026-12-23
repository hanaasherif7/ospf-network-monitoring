import asyncio
import sqlite3
import time
from datetime import datetime
from pysnmp.hlapi.v3arch.asyncio import (
    SnmpEngine,
    CommunityData,
    UdpTransportTarget,
    ContextData,
    ObjectType,
    ObjectIdentity,
    get_cmd,
    walk_cmd,
)

# --- Configuration ---
DB_NAME = "ospf_monitoring.db"
COMMUNITY = "ospf_ro"          # Must match the community configured on routers
POLL_INTERVAL = 30             # Polling interval in seconds
DURATION_HOURS = 3             # Total runtime in hours

# Router dictionary: router_id -> reachable management/loopback IP
ROUTERS = {
    "R1": "1.1.1.1",
    "R2": "2.2.2.2",
    "R3": "3.3.3.3",
    "R4": "4.4.4.4",
    "R5": "5.5.5.5",
    "R6": "6.6.6.6",
    "R7": "7.7.7.7",
    "R8": "8.8.8.8",
    "R9": "9.9.9.9",
}

# Only monitor active physical FastEthernet interfaces
TARGET_INTERFACES = {"FastEthernet0/0", "FastEthernet0/1", "FastEthernet1/0", "FastEthernet2/0"}

# Standard IF-MIB OIDs
OID_IF_DESCR      = "1.3.6.1.2.1.2.2.1.2"
OID_IF_SPEED      = "1.3.6.1.2.1.2.2.1.5"
OID_IF_OPERSTATUS = "1.3.6.1.2.1.2.2.1.8"
OID_IF_IN_OCTETS  = "1.3.6.1.2.1.2.2.1.10"
OID_IF_IN_ERRORS  = "1.3.6.1.2.1.2.2.1.14"
OID_IF_OUT_OCTETS = "1.3.6.1.2.1.2.2.1.16"
OID_IF_OUT_ERRORS = "1.3.6.1.2.1.2.2.1.20"

# Store previous readings to calculate bandwidth utilization
# Format: prev_stats[(router_id, if_name)] = (timestamp_sec, in_octets, out_octets)
prev_stats = {}


def init_db():
    conn = sqlite3.connect(DB_NAME, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL;")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS snmp_logs (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            router_id TEXT,
            interface TEXT,
            interface_status TEXT,
            in_octets INTEGER,
            out_octets INTEGER,
            in_errors INTEGER,
            out_errors INTEGER,
            bandwidth_utilization REAL
        )
    """)
    conn.commit()
    conn.close()


async def snmp_get(engine, ip, oid):
    transport = await UdpTransportTarget.create((ip, 161), timeout=2, retries=1)
    errorIndication, errorStatus, errorIndex, varBinds = await get_cmd(
        engine,
        CommunityData(COMMUNITY, mpModel=1),  # mpModel=1 means SNMPv2c
        transport,
        ContextData(),
        ObjectType(ObjectIdentity(oid)),
    )
    if errorIndication or errorStatus:
        return None
    return varBinds[0][1]


async def get_interface_indexes(engine, ip):
    """Retrieve SNMP interface indexes for the target interfaces."""
    transport = await UdpTransportTarget.create((ip, 161), timeout=2, retries=1)
    interfaces = {}
    async for errorIndication, errorStatus, errorIndex, varBinds in walk_cmd(
        engine,
        CommunityData(COMMUNITY, mpModel=1),
        transport,
        ContextData(),
        ObjectType(ObjectIdentity(OID_IF_DESCR)),
        lexicographicMode=False,
    ):
        if errorIndication or errorStatus:
            print(f"    -> Detail: {errorIndication or errorStatus.prettyPrint()}")
            break
        for oid, val in varBinds:
            if_name = str(val)
            if if_name in TARGET_INTERFACES:
                if_index = str(oid).split(".")[-1]
                interfaces[if_index] = if_name
    return interfaces


async def collect_from_router(engine, router_id, ip, conn):
    interfaces = await get_interface_indexes(engine, ip)
    if not interfaces:
        print(f"[!] Could not reach {router_id} ({ip})")
        return

    now_iso = datetime.now().isoformat(timespec="seconds")
    now_sec = time.time()
    cursor = conn.cursor()

    for idx, if_name in interfaces.items():
        status_raw  = await snmp_get(engine, ip, f"{OID_IF_OPERSTATUS}.{idx}")
        speed_raw   = await snmp_get(engine, ip, f"{OID_IF_SPEED}.{idx}")
        in_oct_raw  = await snmp_get(engine, ip, f"{OID_IF_IN_OCTETS}.{idx}")
        out_oct_raw = await snmp_get(engine, ip, f"{OID_IF_OUT_OCTETS}.{idx}")
        in_err_raw  = await snmp_get(engine, ip, f"{OID_IF_IN_ERRORS}.{idx}")
        out_err_raw = await snmp_get(engine, ip, f"{OID_IF_OUT_ERRORS}.{idx}")

        if None in (status_raw, speed_raw, in_oct_raw, out_oct_raw, in_err_raw, out_err_raw):
            continue

        status = "up" if int(status_raw) == 1 else "down"
        speed_bps = int(speed_raw) or 100_000_000
        in_octets = int(in_oct_raw)
        out_octets = int(out_oct_raw)
        in_errors = int(in_err_raw)
        out_errors = int(out_err_raw)

        # Calculate bandwidth utilization percentage
        key = (router_id, if_name)
        utilization = 0.0
        if key in prev_stats:
            prev_time, prev_in, prev_out = prev_stats[key]
            dt = now_sec - prev_time
            if dt > 0:
                delta_in = max(0, in_octets - prev_in)
                delta_out = max(0, out_octets - prev_out)
                utilization = ((delta_in + delta_out) * 8) / (speed_bps * dt) * 100
                utilization = round(utilization, 4)

        prev_stats[key] = (now_sec, in_octets, out_octets)

        cursor.execute("""
            INSERT INTO snmp_logs (
                timestamp, router_id, interface, interface_status,
                in_octets, out_octets, in_errors, out_errors, bandwidth_utilization
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            now_iso, router_id, if_name, status,
            in_octets, out_octets, in_errors, out_errors, utilization
        ))

    conn.commit()
    print(f"[+] Logged {len(interfaces)} interfaces from {router_id} at {now_iso}")


async def main():
    init_db()
    engine = SnmpEngine()
    conn = sqlite3.connect(DB_NAME, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL;")

    end_time = time.time() + (DURATION_HOURS * 3600)
    print(f"Starting SNMP data collection for {DURATION_HOURS} hours (interval: {POLL_INTERVAL}s)...")

    try:
        while time.time() < end_time:
            cycle_start = time.time()
            for router_id, ip in ROUTERS.items():
                try:
                    await collect_from_router(engine, router_id, ip, conn)
                except Exception as e:
                    print(f"[X] Error polling {router_id}: {e}")

            elapsed = time.time() - cycle_start
            sleep_time = max(1, POLL_INTERVAL - elapsed)
            await asyncio.sleep(sleep_time)
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\nCollection stopped manually.")
    finally:
        conn.close()
        engine.close_dispatcher()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nSNMP monitoring stopped by user.")