import telnetlib
import time
import re
from datetime import datetime
import sqlite3

# Database configuration
DB_NAME = "ospf_monitoring.db"

# Router IDs
ROUTERS = {
    "R1": "1.1.1.1",
    "R2": "2.2.2.2",
    "R3": "3.3.3.3",
    "R4": "4.4.4.4",
    "R5": "5.5.5.5",
    "R6": "6.6.6.6",
    "R7": "7.7.7.7",
    "R8": "8.8.8.8",
    "R9": "9.9.9.9"
}

# Router Console Ports
CONSOLE_PORTS = {
    "R1": 5075,
    "R2": 5076,
    "R3": 5077,
    "R4": 5078,
    "R5": 5079,
    "R6": 5080,
    "R7": 5081,
    "R8": 5082,
    "R9": 5083
}

TABLE_NAME = "ospf_logs"

# Telnet configuration
HOST = "127.0.0.1"

# Monitoring configuration
MONITORING_DURATION = 3 * 60 * 60
COLLECTION_INTERVAL = 60  # 1 minute


# Connect to SQLite database
def connect_database():
    connection = sqlite3.connect(DB_NAME, timeout=30)
    connection.execute("PRAGMA journal_mode=WAL;")
    return connection


# Create OSPF logs table
def create_table():
    connection = connect_database()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ospf_logs (
            log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            router_id TEXT NOT NULL,
            area_id TEXT,
            neighbor_router_id TEXT,
            neighbor_state TEXT,
            interface TEXT,
            ospf_cost INTEGER
        )
    """)

    connection.commit()
    connection.close()


# Clear old OSPF logs
# Manual use only. Do not call during normal monitoring.
def clear_table():
    connection = connect_database()
    cursor = connection.cursor()

    cursor.execute("DELETE FROM ospf_logs")
    cursor.execute(
        "DELETE FROM sqlite_sequence WHERE name = ?",
        (TABLE_NAME,)
    )

    connection.commit()
    connection.close()

    print("Old OSPF records deleted successfully.")


# Save OSPF log into database
def save_ospf_log(
    router_id,
    area_id,
    neighbor_router_id,
    neighbor_state,
    interface,
    ospf_cost
):
    connection = connect_database()
    cursor = connection.cursor()

    cursor.execute("""
        INSERT INTO ospf_logs (
            timestamp,
            router_id,
            area_id,
            neighbor_router_id,
            neighbor_state,
            interface,
            ospf_cost
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        router_id,
        area_id,
        neighbor_router_id,
        neighbor_state,
        interface,
        ospf_cost
    ))

    connection.commit()
    connection.close()


# Get router ID using router name
def get_router_id(router_name):
    return ROUTERS[router_name]


# Parse OSPF neighbors output
def parse_neighbors(output):

    neighbors = []

    lines = output.splitlines()

    for line in lines:

        match = re.search(
            r"(\d+\.\d+\.\d+\.\d+)\s+\d+\s+(\S+)\s+\S+\s+\S+\s+(\S+)",
            line
        )

        if match:
            neighbor_router_id = match.group(1)
            neighbor_state = match.group(2)
            interface = match.group(3)

            neighbors.append({
                "neighbor_router_id": neighbor_router_id,
                "neighbor_state": neighbor_state,
                "interface": interface
            })

    return neighbors


# Parse OSPF interfaces output
def parse_interfaces(output):

    interfaces = []

    lines = output.splitlines()

    for line in lines:

        match = re.search(
            r"^(\S+)\s+\d+\s+(\d+)\s+\S+\s+(\d+)\s+",
            line.strip()
        )

        if match:
            interface = match.group(1)
            area_id = match.group(2)
            ospf_cost = int(match.group(3))

            interfaces.append({
                "interface": interface,
                "area_id": area_id,
                "ospf_cost": ospf_cost
            })

    return interfaces


# Normalize interface names
def normalize_interface(interface):

    interface = interface.lower()

    interface = interface.replace("fastethernet", "fa")
    interface = interface.replace("gigabitethernet", "gi")
    interface = interface.replace("ethernet", "eth")
    interface = interface.replace("serial", "se")

    return interface


# Match neighbors with their interfaces
def match_ospf_data(neighbors, interfaces, router_id):

    ospf_records = []

    # Create a dictionary of interfaces for faster matching
    interfaces_dict = {}

    for interface in interfaces:

        normalized_name = normalize_interface(
            interface["interface"]
        )

        interfaces_dict[normalized_name] = interface

    # Match each neighbor with its interface
    for neighbor in neighbors:

        normalized_name = normalize_interface(
            neighbor["interface"]
        )

        if normalized_name in interfaces_dict:

            interface_data = interfaces_dict[normalized_name]

            record = {
                "router_id": router_id,
                "area_id": interface_data["area_id"],
                "neighbor_router_id": neighbor["neighbor_router_id"],
                "neighbor_state": neighbor["neighbor_state"],
                "interface": neighbor["interface"],
                "ospf_cost": interface_data["ospf_cost"]
            }

            ospf_records.append(record)

        else:
            print(
                "Warning: No interface information found for",
                neighbor["interface"]
            )

    return ospf_records


# Execute a command and read its output
def execute_command(tn, command, prompt):

    tn.write(command.encode("ascii") + b"\r\n")

    output = tn.read_until(
        prompt.encode("ascii"),
        timeout=10
    )

    return output.decode("ascii", errors="ignore")


# Connect to a router and collect OSPF data
def test_connection(router_name):

    port = CONSOLE_PORTS[router_name]
    router_id = get_router_id(router_name)
    prompt = router_name + "#"

    print("\nConnecting to", router_name, "...")
    print("Console Port:", port)

    tn = None

    try:
        # Connect to router console
        tn = telnetlib.Telnet(HOST, port, timeout=10)

        # Cancel any previous command
        tn.write(b"\x03")
        time.sleep(1)

        # Send Enter to get router prompt
        tn.write(b"\r\n")

        initial_output = tn.read_until(
            prompt.encode("ascii"),
            timeout=10
        )

        if prompt.encode("ascii") not in initial_output:
            print("Could not detect", router_name, "prompt.")
            return

        # Clear old received data
        time.sleep(1)
        tn.read_very_eager()

        # Disable terminal pagination
        response = execute_command(
            tn,
            "terminal length 0",
            prompt
        )

        if prompt not in response:
            print("Could not configure terminal.")
            return

        # Execute first OSPF command
        print("\nSending OSPF neighbor command to", router_name, "...")

        neighbors_output = execute_command(
            tn,
            "show ip ospf neighbor",
            prompt
        )

        print("\n========== OSPF NEIGHBORS OUTPUT ==========")
        print(neighbors_output)
        print("===========================================\n")

        # Parse neighbors output
        neighbors = parse_neighbors(neighbors_output)

        print("========== PARSED NEIGHBORS ==========")

        for neighbor in neighbors:
            print(neighbor)

        print("Total neighbors found:", len(neighbors))
        print("======================================\n")

        # Execute second OSPF command
        print("Sending OSPF interface brief command to", router_name, "...")

        interfaces_output = execute_command(
            tn,
            "show ip ospf interface brief",
            prompt
        )

        print("\n========== OSPF INTERFACES OUTPUT ==========")
        print(interfaces_output)
        print("============================================\n")

        # Parse interfaces output
        interfaces = parse_interfaces(interfaces_output)

        print("========== PARSED INTERFACES ==========")

        for interface in interfaces:
            print(interface)

        print("Total interfaces found:", len(interfaces))
        print("========================================\n")

        # Match neighbors with their interfaces
        ospf_records = match_ospf_data(
            neighbors,
            interfaces,
            router_id
        )

        print("========== FINAL OSPF RECORDS ==========")

        for record in ospf_records:
            print(record)

        print("Total OSPF records:", len(ospf_records))
        print("========================================\n")

        # Save OSPF records into SQLite database
        for record in ospf_records:

            save_ospf_log(
                record["router_id"],
                record["area_id"],
                record["neighbor_router_id"],
                record["neighbor_state"],
                record["interface"],
                record["ospf_cost"]
            )

        print(
            "OSPF records saved successfully for",
            router_name
        )

    except Exception as error:
        print("An error occurred with", router_name, ":", error)

    finally:
        if tn is not None:
            tn.close()


# Get total number of OSPF records
def get_total_records():

    connection = connect_database()
    cursor = connection.cursor()

    cursor.execute("SELECT COUNT(*) FROM ospf_logs")
    total = cursor.fetchone()[0]

    connection.close()

    return total


# Start OSPF monitoring for 3 hours
def start_monitoring():

    start_time = time.monotonic()
    end_time = start_time + MONITORING_DURATION

    round_number = 1

    print("\n========================================")
    print("       OSPF MONITORING STARTED")
    print("       Duration: 3 Hours")
    print("       Interval: 60 Seconds")
    print("========================================")

    try:
        while time.monotonic() < end_time:

            round_start = time.monotonic()
            records_before = get_total_records()

            print("\n========================================")
            print("COLLECTION ROUND:", round_number)
            print("Time:", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            print("========================================")

            for router_name in ROUTERS:

                if time.monotonic() >= end_time:
                    print("Monitoring duration reached.")
                    break

                test_connection(router_name)

            records_after = get_total_records()

            print(
                "\nRecords saved in this round:",
                records_after - records_before
            )

            round_number += 1

            elapsed_time = time.monotonic() - round_start
            remaining_time = COLLECTION_INTERVAL - elapsed_time

            if remaining_time > 0 and time.monotonic() < end_time:

                print("\nWaiting for next collection round...")

                time.sleep(
                    min(
                        remaining_time,
                        end_time - time.monotonic()
                    )
                )

    except KeyboardInterrupt:
        print("\nMonitoring stopped by user.")

    finally:
        total_duration = time.monotonic() - start_time

        print("\n========================================")
        print("       OSPF MONITORING FINISHED")
        print("Total collection rounds:", round_number - 1)
        print("Total records in database:", get_total_records())
        print(
            "Actual duration in minutes:",
            round(total_duration / 60, 2)
        )
        print("========================================")


# Run OSPF monitoring
if __name__ == "__main__":

    create_table()

    start_monitoring()