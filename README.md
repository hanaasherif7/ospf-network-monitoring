# OSPF Network Monitoring and Data Collection

A Python-based monitoring system for an OSPF network built in GNS3. It collects data from the routers and stores it in an SQLite database, `ospf_monitoring.db`, over a 3-hour run.

## Data sources and tables

| Source | Table contents |
|---|---|
| SNMP | log_id, timestamp, router_id, interface, interface_status, in_octets, out_octets, in_errors, out_errors, bandwidth_utilization |
| ICMP | log_id, timestamp, source_router, destination, latency_ms, packet_loss, connectivity_status |
| Syslog | event_id, timestamp, router_id, severity, facility, event_type, message |
| OSPF status | log_id, timestamp, router_id, area_id, neighbor_router_id, neighbor_state, interface, ospf_cost |

## Requirements

- Python 3
- GNS3 with the project topology (routers R1 to R9)
- Netmiko: `pip install netmiko`

## Running the ICMP monitor

1. Open the GNS3 project, start all routers and wait for OSPF to converge.
2. Check that the console ports match `CONSOLE_PORTS` in `icmp_monitoring.py` (default 5010 to 5018).
3. Close any open console windows for the routers.
4. Run `python icmp_monitoring.py`

The script connects to router consoles over Telnet, sends `ping <ip> repeat 5` every 60 seconds (longer if a cycle takes more than that) for 3 hours, and saves the results in the `icmp_logs` table.

| Status | Meaning |
|---|---|
| UP | 100% of pings succeeded |
| DEGRADED | Some pings succeeded |
| DOWN | No replies, or the router could not be reached |

## Viewing the results

Open `ospf_monitoring.db` with DB Browser for SQLite, or run:

```sql
SELECT * FROM icmp_logs ORDER BY log_id DESC LIMIT 20;
```
## Running the OSPF Monitor

The OSPF monitoring script collects OSPF neighbor and interface information from nine routers in the GNS3 network and stores the collected data in an SQLite database.

### Network Configuration

- 9 routers (R1 to R9).
- Area 0: R1, R2, R3.
- Area 1: R4, R5, R6.
- Area 2: R7, R8, R9.
- Routers R2 and R3 act as Area Border Routers (ABRs).

### Requirements

- Python 3.12 or earlier (for the built-in `telnetlib` module).
- GNS3 with all nine routers running.
- Router console ports configured from 5075 to 5083.

### How to Run

1. Start the GNS3 topology and wait for OSPF to converge.
2. Make sure the console ports match the `CONSOLE_PORTS` configuration in `ospf_collector.py`.
3. Open a terminal in the project directory.
4. Run:

   `python ospf_collector.py`

### Data Collection

The script connects to each router through Telnet and executes:

- `show ip ospf neighbor`
- `show ip ospf interface brief`

It parses the command outputs, matches OSPF neighbors with their interfaces, and collects:

- Router ID
- Area ID
- Neighbor Router ID
- Neighbor State
- Interface
- OSPF Cost
- Timestamp

### Monitoring Configuration

- Monitoring duration: 3 hours.
- Collection interval: 60 seconds (1 minute).
- Database: `ospf_monitoring.db`.
- Table: `ospf_logs`.

The SQLite database is created automatically when the script runs.
