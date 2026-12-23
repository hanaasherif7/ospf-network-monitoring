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
