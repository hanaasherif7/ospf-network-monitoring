
import telnetlib
import time
import re
from datetime import datetime
import sqlite3


# ==========================================
# 1. DATABASE CONFIGURATION
# ==========================================

DB_NAME = "ospf_monitoring.db"
TABLE_NAME = "ospf_logs"
HOST = "127.0.0.1"


# ==========================================
# 2. ROUTER CONFIGURATION
# ==========================================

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


# ==========================================
# 3. MONITORING CONFIGURATION
# ==========================================

MONITORING_DURATION = 3 * 60 * 60
COLLECTION_INTERVAL = 60

previous_snapshots = {}
previous_routes = {}


# ==========================================
# 4. DATABASE FUNCTIONS
# ==========================================

def connect_database():

    return sqlite3.connect(DB_NAME)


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

    cursor.execute("PRAGMA table_info(ospf_logs)")

    existing_columns = [
        column[1] for column in cursor.fetchall()
    ]

    new_columns = {
        "event_type": "TEXT",
        "old_ospf_cost": "INTEGER",
        "new_ospf_cost": "INTEGER",
        "event_details": "TEXT"
    }

    for column_name, column_type in new_columns.items():

        if column_name not in existing_columns:

            cursor.execute(
                f"ALTER TABLE ospf_logs ADD COLUMN "
                f"{column_name} {column_type}"
            )

            print("Column added:", column_name)

    connection.commit()
    connection.close()

    print("OSPF database table is ready.")


# Manual use only. Do not call during monitoring.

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


# ==========================================
# 5. SAVE PERIODIC OSPF RECORDS
# ==========================================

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


# ==========================================
# 6. SAVE OSPF EVENTS
# ==========================================

def save_event_log(
    router_name,
    event_type,
    neighbor_router_id=None,
    neighbor_state=None,
    interface=None,
    area_id=None,
    old_ospf_cost=None,
    new_ospf_cost=None,
    event_details=None
):

    connection = connect_database()
    cursor = connection.cursor()

    timestamp = datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    cursor.execute("""
        INSERT INTO ospf_logs (
            timestamp,
            router_id,
            area_id,
            neighbor_router_id,
            neighbor_state,
            interface,
            ospf_cost,
            event_type,
            old_ospf_cost,
            new_ospf_cost,
            event_details
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        timestamp,
        get_router_id(router_name),
        area_id,
        neighbor_router_id,
        neighbor_state,
        interface,
        new_ospf_cost,
        event_type,
        old_ospf_cost,
        new_ospf_cost,
        event_details
    ))

    connection.commit()
    connection.close()

    print("EVENT SAVED:", event_type, "-", router_name)


# ==========================================
# 7. SAVE OSPF ROUTING TABLE RECORDS
# ==========================================

def save_ospf_route(
    router_name,
    network,
    route_type,
    metric,
    next_hop,
    interface
):

    connection = connect_database()
    cursor = connection.cursor()

    timestamp = datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    event_details = (
        f"Network: {network} | "
        f"Route Type: {route_type} | "
        f"Metric: {metric} | "
        f"Next Hop: {next_hop}"
    )

    cursor.execute("""
        INSERT INTO ospf_logs (
            timestamp,
            router_id,
            interface,
            ospf_cost,
            event_type,
            event_details
        )
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        timestamp,
        get_router_id(router_name),
        interface,
        metric,
        "ROUTE_VERIFICATION",
        event_details
    ))

    connection.commit()
    connection.close()

    print(
        "ROUTE SAVED:",
        router_name,
        network,
        "Metric:",
        metric
    )


# ==========================================
# 8. ROUTER ID FUNCTION
# ==========================================

def get_router_id(router_name):

    return ROUTERS[router_name]


# ==========================================
# 9. PARSE OSPF NEIGHBORS
# ==========================================

def parse_neighbors(output):

    neighbors = []

    for line in output.splitlines():

        match = re.search(
            r"(\d+\.\d+\.\d+\.\d+)\s+\d+\s+(\S+)\s+\S+\s+\S+\s+(\S+)",
            line
        )

        if match:

            neighbors.append({
                "neighbor_router_id": match.group(1),
                "neighbor_state": match.group(2),
                "interface": match.group(3)
            })

    return neighbors


# ==========================================
# 10. PARSE OSPF INTERFACES
# ==========================================

def parse_interfaces(output):

    interfaces = []

    for line in output.splitlines():

        match = re.search(
            r"^(\S+)\s+\d+\s+(\d+)\s+\S+\s+(\d+)\s+",
            line.strip()
        )

        if match:

            interfaces.append({
                "interface": match.group(1),
                "area_id": match.group(2),
                "ospf_cost": int(match.group(3))
            })

    return interfaces


# ==========================================
# 11. PARSE OSPF ROUTING TABLE
# ==========================================

def parse_ospf_routes(output):

    routes = []

    route_pattern = re.compile(
        r"^\s*(O(?:\s+(?:IA|E1|E2|N1|N2))?)"
        r"\s+(\d+\.\d+\.\d+\.\d+/\d+)"
        r"\s+\[\d+/(\d+)\]"
        r"\s+via\s+(\d+\.\d+\.\d+\.\d+)"
        r"\s*,\s*[^,]*,\s*(\S+)\s*$"
    )

    for line in output.splitlines():

        match = route_pattern.search(line)

        if match:

            routes.append({
                "route_type": match.group(1).strip(),
                "network": match.group(2),
                "metric": int(match.group(3)),
                "next_hop": match.group(4),
                "interface": match.group(5)
            })

    return routes


# ==========================================
# 12. NORMALIZE INTERFACE NAMES
# ==========================================

def normalize_interface(interface):

    interface = interface.lower()

    interface = interface.replace(
        "fastethernet", "fa"
    )

    interface = interface.replace(
        "gigabitethernet", "gi"
    )

    interface = interface.replace(
        "ethernet", "eth"
    )

    interface = interface.replace(
        "serial", "se"
    )

    return interface


# ==========================================
# 13. MATCH NEIGHBORS WITH INTERFACES
# ==========================================

def match_ospf_data(neighbors, interfaces, router_id):

    ospf_records = []

    interfaces_dict = {}

    for interface in interfaces:

        normalized_name = normalize_interface(
            interface["interface"]
        )

        interfaces_dict[normalized_name] = interface

    for neighbor in neighbors:

        normalized_name = normalize_interface(
            neighbor["interface"]
        )

        if normalized_name in interfaces_dict:

            interface_data = interfaces_dict[
                normalized_name
            ]

            record = {
                "router_id": router_id,
                "area_id": interface_data["area_id"],
                "neighbor_router_id": neighbor[
                    "neighbor_router_id"
                ],
                "neighbor_state": neighbor[
                    "neighbor_state"
                ],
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


# ==========================================
# 14. DETECT ROUTING TABLE CHANGES
# ==========================================

def detect_route_changes(
    router_name,
    current_routes,
    routes_valid
):

    # Do not compare if command failed
    if not routes_valid:

        print(
            "Route comparison skipped for",
            router_name,
            "- routing table collection failed."
        )

        return

    # Do not treat empty parsing as route removal
    if not current_routes:

        print(
            "Route comparison skipped for",
            router_name,
            "- no routes were parsed."
        )

        return

    # Get previous routing table
    previous = previous_routes.get(router_name)

    # First successful collection = Baseline
    if previous is None:

        previous_routes[router_name] = {
            route["network"]: route.copy()
            for route in current_routes
        }

        print(
            "Route baseline saved for",
            router_name,
            "- Routes:",
            len(current_routes)
        )

        return

    # Convert current routes to dictionary
    current_dict = {
        route["network"]: route
        for route in current_routes
    }

    previous_dict = previous

    old_networks = set(previous_dict.keys())
    new_networks = set(current_dict.keys())

    # ======================================
    # A. DETECT NEW ROUTES
    # ======================================

    added_networks = new_networks - old_networks

    for network in added_networks:

        route = current_dict[network]

        save_event_log(
            router_name=router_name,
            event_type="ROUTE_ADDED",
            interface=route["interface"],
            new_ospf_cost=route["metric"],
            event_details=(
                f"New OSPF route added | "
                f"Network: {network} | "
                f"Route Type: {route['route_type']} | "
                f"Metric: {route['metric']} | "
                f"Next Hop: {route['next_hop']} | "
                f"Interface: {route['interface']}"
            )
        )

    # ======================================
    # B. DETECT REMOVED ROUTES
    # ======================================

    removed_networks = old_networks - new_networks

    for network in removed_networks:

        route = previous_dict[network]

        save_event_log(
            router_name=router_name,
            event_type="ROUTE_REMOVED",
            interface=route["interface"],
            old_ospf_cost=route["metric"],
            event_details=(
                f"OSPF route removed | "
                f"Network: {network} | "
                f"Old Route Type: {route['route_type']} | "
                f"Old Metric: {route['metric']} | "
                f"Old Next Hop: {route['next_hop']} | "
                f"Old Interface: {route['interface']}"
            )
        )

    # ======================================
    # C. DETECT CHANGES IN EXISTING ROUTES
    # ======================================

    common_networks = old_networks & new_networks

    for network in common_networks:

        old_route = previous_dict[network]
        new_route = current_dict[network]

        changes = []

        # Check Next Hop
        if old_route["next_hop"] != new_route["next_hop"]:

            changes.append(
                f"Next Hop: {old_route['next_hop']} "
                f"-> {new_route['next_hop']}"
            )

        # Check Metric
        if old_route["metric"] != new_route["metric"]:

            changes.append(
                f"Metric: {old_route['metric']} "
                f"-> {new_route['metric']}"
            )

        # Check Interface
        if old_route["interface"] != new_route["interface"]:

            changes.append(
                f"Interface: {old_route['interface']} "
                f"-> {new_route['interface']}"
            )

        # Check Route Type
        if old_route["route_type"] != new_route["route_type"]:

            changes.append(
                f"Route Type: {old_route['route_type']} "
                f"-> {new_route['route_type']}"
            )

        # Save one event if any property changed
        if changes:

            save_event_log(
                router_name=router_name,
                event_type="ROUTING_TABLE_CHANGE",
                interface=new_route["interface"],
                old_ospf_cost=old_route["metric"],
                new_ospf_cost=new_route["metric"],
                event_details=(
                    f"OSPF routing path changed | "
                    f"Network: {network} | "
                    + " | ".join(changes)
                )
            )

    # ======================================
    # D. UPDATE PREVIOUS ROUTING TABLE
    # ======================================

    previous_routes[router_name] = {
        route["network"]: route.copy()
        for route in current_routes
    }

    print(
        "Route comparison completed for",
        router_name
    )

    print(
        "Added:",
        len(added_networks),
        "| Removed:",
        len(removed_networks)
    )


# ==========================================
# 15. DETECT OSPF EVENTS
# ==========================================

def detect_events(router_name, snapshot):

    previous = previous_snapshots.get(router_name)

    # First successful collection is the baseline
    if previous is None:

        print(
            "Baseline snapshot saved for",
            router_name
        )

        previous_snapshots[router_name] = snapshot

        # Save first valid routing table baseline
        detect_route_changes(
            router_name,
            snapshot["routes"],
            snapshot["routes_valid"]
        )

        return

    previous_neighbors = previous["neighbors"]
    current_neighbors = snapshot["neighbors"]

    previous_interfaces = previous["interfaces"]
    current_interfaces = snapshot["interfaces"]

    # --------------------------------------
    # A. DETECT NEIGHBOR FAILURE / RECOVERY
    # --------------------------------------

    all_neighbor_keys = (
        set(previous_neighbors.keys())
        | set(current_neighbors.keys())
    )

    for neighbor_key in all_neighbor_keys:

        old_neighbor = previous_neighbors.get(
            neighbor_key
        )

        new_neighbor = current_neighbors.get(
            neighbor_key
        )

        # Neighbor existed before but disappeared
        if old_neighbor is not None and new_neighbor is None:

            old_state = old_neighbor["neighbor_state"]

            if old_state.upper().startswith("FULL"):

                save_event_log(
                    router_name=router_name,
                    event_type="NEIGHBOR_FAILURE",
                    neighbor_router_id=old_neighbor[
                        "neighbor_router_id"
                    ],
                    neighbor_state="DOWN",
                    interface=old_neighbor["interface"],
                    area_id=old_neighbor.get("area_id"),
                    event_details=(
                        "OSPF neighbor disappeared from "
                        "the successful neighbor command output."
                    )
                )

                current_neighbors[neighbor_key] = {
                    **old_neighbor,
                    "neighbor_state": "DOWN"
                }

        # Neighbor is present in current snapshot
        elif new_neighbor is not None:

            new_state = new_neighbor["neighbor_state"]

            if old_neighbor is not None:

                old_state = old_neighbor["neighbor_state"]

                old_is_full = old_state.upper().startswith(
                    "FULL"
                )

                new_is_full = new_state.upper().startswith(
                    "FULL"
                )

                # FULL changed to a non-FULL state
                if old_is_full and not new_is_full:

                    save_event_log(
                        router_name=router_name,
                        event_type="NEIGHBOR_FAILURE",
                        neighbor_router_id=new_neighbor[
                            "neighbor_router_id"
                        ],
                        neighbor_state=new_state,
                        interface=new_neighbor["interface"],
                        area_id=new_neighbor.get("area_id"),
                        event_details=(
                            "OSPF neighbor state changed from "
                            + old_state + " to " + new_state
                        )
                    )

                # Non-FULL changed to FULL
                elif not old_is_full and new_is_full:

                    save_event_log(
                        router_name=router_name,
                        event_type="NEIGHBOR_RECOVERY",
                        neighbor_router_id=new_neighbor[
                            "neighbor_router_id"
                        ],
                        neighbor_state=new_state,
                        interface=new_neighbor["interface"],
                        area_id=new_neighbor.get("area_id"),
                        event_details=(
                            "OSPF neighbor recovered. "
                            "State changed from "
                            + old_state + " to " + new_state
                        )
                    )

            # A neighbor appears for the first time
            else:

                if new_state.upper().startswith("FULL"):

                    save_event_log(
                        router_name=router_name,
                        event_type="NEIGHBOR_RECOVERY",
                        neighbor_router_id=new_neighbor[
                            "neighbor_router_id"
                        ],
                        neighbor_state=new_state,
                        interface=new_neighbor["interface"],
                        area_id=new_neighbor.get("area_id"),
                        event_details=(
                            "Previously missing OSPF neighbor "
                            "appeared in FULL state."
                        )
                    )

    # --------------------------------------
    # B. DETECT OSPF COST CHANGES
    # --------------------------------------

    for interface_key in (
        set(previous_interfaces.keys())
        & set(current_interfaces.keys())
    ):

        old_interface = previous_interfaces[
            interface_key
        ]

        new_interface = current_interfaces[
            interface_key
        ]

        old_cost = old_interface["ospf_cost"]
        new_cost = new_interface["ospf_cost"]

        if old_cost != new_cost:

            save_event_log(
                router_name=router_name,
                event_type="OSPF_COST_CHANGE",
                interface=new_interface["interface"],
                area_id=new_interface["area_id"],
                old_ospf_cost=old_cost,
                new_ospf_cost=new_cost,
                event_details=(
                    "OSPF cost changed from "
                    + str(old_cost)
                    + " to "
                    + str(new_cost)
                )
            )

    # --------------------------------------
    # C. DETECT ROUTING TABLE CHANGES
    # --------------------------------------

    detect_route_changes(
        router_name,
        snapshot["routes"],
        snapshot["routes_valid"]
    )

    # Save latest successful snapshot
    previous_snapshots[router_name] = snapshot


# ==========================================
# 16. EXECUTE ROUTER COMMAND
# ==========================================

def execute_command(tn, command, prompt):

    tn.write(
        command.encode("ascii") + b"\r\n"
    )

    output = tn.read_until(
        prompt.encode("ascii"),
        timeout=10
    )

    return output.decode(
        "ascii",
        errors="ignore"
    )


# ==========================================
# 17. CONNECT AND COLLECT OSPF DATA
# ==========================================

def test_connection(router_name):

    port = CONSOLE_PORTS[router_name]
    router_id = get_router_id(router_name)
    prompt = router_name + "#"

    print("\nConnecting to", router_name, "...")
    print("Console Port:", port)

    tn = None

    try:

        # Connect to router console
        tn = telnetlib.Telnet(
            HOST,
            port,
            timeout=10
        )

        tn.write(b"\x03")
        time.sleep(1)
        tn.write(b"\r\n")

        initial_output = tn.read_until(
            prompt.encode("ascii"),
            timeout=10
        )

        if prompt.encode("ascii") not in initial_output:

            print(
                "Could not detect",
                router_name,
                "prompt."
            )

            return None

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
            return None

        # ----------------------------------
        # A. GET OSPF NEIGHBORS
        # ----------------------------------

        print(
            "\nSending OSPF neighbor command to",
            router_name,
            "..."
        )

        neighbors_output = execute_command(
            tn,
            "show ip ospf neighbor",
            prompt
        )

        if prompt not in neighbors_output:

            print(
                "Invalid OSPF neighbor command response."
            )

            return None

        print("\n========== OSPF NEIGHBORS OUTPUT ==========")
        print(neighbors_output)
        print("===========================================\n")

        neighbors = parse_neighbors(neighbors_output)

        print("========== PARSED NEIGHBORS ==========")

        for neighbor in neighbors:
            print(neighbor)

        print("Total neighbors found:", len(neighbors))
        print("======================================\n")

        # ----------------------------------
        # B. GET OSPF INTERFACES
        # ----------------------------------

        print(
            "Sending OSPF interface brief command to",
            router_name,
            "..."
        )

        interfaces_output = execute_command(
            tn,
            "show ip ospf interface brief",
            prompt
        )

        if prompt not in interfaces_output:

            print(
                "Invalid OSPF interface command response."
            )

            return None

        print("\n========== OSPF INTERFACES OUTPUT ==========")
        print(interfaces_output)
        print("============================================\n")

        interfaces = parse_interfaces(interfaces_output)

        print("========== PARSED INTERFACES ==========")

        for interface in interfaces:
            print(interface)

        print("Total interfaces found:", len(interfaces))
        print("========================================\n")

        if not interfaces:

            print(
                "No valid OSPF interfaces found. "
                "Snapshot will not be used."
            )

            return None

        # ----------------------------------
        # C. GET OSPF ROUTING TABLE
        # ----------------------------------

        print(
            "\nSending OSPF routing table command to",
            router_name,
            "..."
        )

        routes_output = execute_command(
            tn,
            "show ip route ospf",
            prompt
        )

        routes = []
        routes_valid = False

        if prompt not in routes_output:

            print(
                "Warning: Could not read OSPF routing table."
            )

        else:

            routes_valid = True

            print(
                "\n========== OSPF ROUTING TABLE OUTPUT =========="
            )

            print(routes_output)

            print(
                "================================================\n"
            )

            routes = parse_ospf_routes(routes_output)

            print("========== PARSED OSPF ROUTES ==========")

            for route in routes:
                print(route)

            print("Total OSPF routes found:", len(routes))
            print("=========================================\n")

            # Save every parsed OSPF route
            for route in routes:

                save_ospf_route(
                    router_name=router_name,
                    network=route["network"],
                    route_type=route["route_type"],
                    metric=route["metric"],
                    next_hop=route["next_hop"],
                    interface=route["interface"]
                )

            if routes:

                print(
                    "OSPF routing table records saved for",
                    router_name
                )

            else:

                print(
                    "No OSPF routes found or parsed for",
                    router_name
                )

        # ----------------------------------
        # D. MATCH NEIGHBORS WITH INTERFACES
        # ----------------------------------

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

        # ----------------------------------
        # E. SAVE PERIODIC RECORDS
        # ----------------------------------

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

        # ----------------------------------
        # F. BUILD SUCCESSFUL SNAPSHOT
        # ----------------------------------

        interfaces_snapshot = {}

        for interface in interfaces:

            normalized_name = normalize_interface(
                interface["interface"]
            )

            interfaces_snapshot[normalized_name] = (
                interface.copy()
            )

        neighbors_snapshot = {}

        for neighbor in neighbors:

            normalized_name = normalize_interface(
                neighbor["interface"]
            )

            interface_data = interfaces_snapshot.get(
                normalized_name
            )

            neighbor_data = neighbor.copy()

            if interface_data is not None:

                neighbor_data["area_id"] = (
                    interface_data["area_id"]
                )

                neighbor_data["ospf_cost"] = (
                    interface_data["ospf_cost"]
                )

            neighbor_key = (
                neighbor["neighbor_router_id"],
                normalized_name
            )

            neighbors_snapshot[neighbor_key] = (
                neighbor_data
            )

        snapshot = {
            "neighbors": neighbors_snapshot,
            "interfaces": interfaces_snapshot,
            "routes": routes,
            "routes_valid": routes_valid
        }

        return snapshot

    except Exception as error:

        print(
            "An error occurred with",
            router_name,
            ":",
            error
        )

        return None

    finally:

        if tn is not None:
            tn.close()


# ==========================================
# 18. GET TOTAL DATABASE RECORDS
# ==========================================

def get_total_records():

    connection = connect_database()
    cursor = connection.cursor()

    cursor.execute(
        "SELECT COUNT(*) FROM ospf_logs"
    )

    total = cursor.fetchone()[0]

    connection.close()

    return total


# ==========================================
# 19. START OSPF MONITORING
# ==========================================

def start_monitoring():

    start_time = time.monotonic()

    end_time = (
        start_time + MONITORING_DURATION
    )

    round_number = 1

    duration_minutes = (
        MONITORING_DURATION // 60
    )

    print("\n========================================")
    print("       OSPF MONITORING STARTED")

    print(
        "       Duration:",
        duration_minutes,
        "Minutes"
    )

    print(
        "       Interval:",
        COLLECTION_INTERVAL,
        "Seconds"
    )

    print("========================================")

    try:

        while time.monotonic() < end_time:

            round_start = time.monotonic()

            records_before = get_total_records()

            print("\n========================================")

            print(
                "COLLECTION ROUND:",
                round_number
            )

            print(
                "Time:",
                datetime.now().strftime(
                    "%Y-%m-%d %H:%M:%S"
                )
            )

            print("========================================")

            for router_name in ROUTERS:

                if time.monotonic() >= end_time:

                    print(
                        "Monitoring duration reached."
                    )

                    break

                snapshot = test_connection(
                    router_name
                )

                if snapshot is not None:

                    detect_events(
                        router_name,
                        snapshot
                    )

                else:

                    print(
                        "No valid snapshot for",
                        router_name,
                        "- event detection skipped."
                    )

            records_after = get_total_records()

            print(
                "\nRecords saved in this round:",
                records_after - records_before
            )

            round_number += 1

            elapsed_time = (
                time.monotonic() - round_start
            )

            remaining_time = (
                COLLECTION_INTERVAL - elapsed_time
            )

            if (
                remaining_time > 0
                and time.monotonic() < end_time
            ):

                print(
                    "\nWaiting for next collection round..."
                )

                time.sleep(
                    min(
                        remaining_time,
                        end_time - time.monotonic()
                    )
                )

    except KeyboardInterrupt:

        print(
            "\nMonitoring stopped by user."
        )

    finally:

        total_duration = (
            time.monotonic() - start_time
        )

        print("\n========================================")
        print("       OSPF MONITORING FINISHED")

        print(
            "Total collection rounds:",
            round_number - 1
        )

        print(
            "Total records in database:",
            get_total_records()
        )

        print(
            "Actual duration in minutes:",
            round(total_duration / 60, 2)
        )

        print("========================================")


# ==========================================
# 20. MAIN
# ==========================================

if __name__ == "__main__":

    create_table()

    start_monitoring()
