#!/usr/bin/env python3
"""
Multi-Language Voice OTP Gateway
Startup System Auto-Detection Script

Detects: IP, OS version, Total RAM, Disk
Auto-calculates: MariaDB buffer sizes based on RAM
Writes: /etc/otp-gateway/system_profile.json
        /etc/otp-gateway/db_tuning.cnf
"""

import os
import json
import socket
import subprocess
from pathlib import Path
from datetime import datetime

CONFIG_DIR = Path("/etc/otp-gateway")
PROFILE_OUT = CONFIG_DIR / "system_profile.json"
DB_TUNING_OUT = CONFIG_DIR / "db_tuning.cnf"


def get_primary_ip() -> str:
    """Get the primary outbound IP address."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


def get_os_version() -> str:
    """Parse /etc/os-release for human-readable OS name."""
    try:
        with open("/etc/os-release") as f:
            data = {}
            for line in f:
                line = line.strip()
                if "=" in line:
                    k, _, v = line.partition("=")
                    data[k] = v.strip('"')
        return data.get("PRETTY_NAME", "Unknown OS")
    except FileNotFoundError:
        return "Unknown OS"


def get_total_ram_mb() -> int:
    """Read total RAM from /proc/meminfo in MB."""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return kb // 1024
    except Exception:
        return 1024
    return 1024


def get_available_ram_mb() -> int:
    """Read available RAM from /proc/meminfo in MB."""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    kb = int(line.split()[1])
                    return kb // 1024
    except Exception:
        return 512
    return 512


def get_disks() -> list:
    """List physical disk partitions with size/used/available."""
    try:
        result = subprocess.run(
            ["df", "-BG", "--output=source,size,used,avail,target"],
            capture_output=True, text=True, timeout=10
        )
        disks = []
        lines = result.stdout.strip().split("\n")[1:]
        for line in lines:
            parts = line.split()
            if parts and parts[0].startswith("/dev/"):
                disks.append({
                    "device": parts[0],
                    "size":   parts[1],
                    "used":   parts[2],
                    "avail":  parts[3],
                    "mount":  parts[4],
                })
        return disks
    except Exception as e:
        return [{"error": str(e)}]


def get_cpu_info() -> dict:
    """Read CPU model and core count."""
    info = {"model": "Unknown", "cores": 1}
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    info["model"] = line.split(":", 1)[1].strip()
                if line.startswith("processor"):
                    info["cores"] = int(line.split(":", 1)[1].strip()) + 1
    except Exception:
        pass
    return info


def calc_db_buffers(ram_mb: int) -> dict:
    """
    Auto-calculate optimal MariaDB/MySQL buffer sizes.

    Rules:
    - InnoDB buffer pool: 70% of total RAM
    - Key buffer: 5% (MyISAM, minimal since using InnoDB)
    - Query cache: 5%
    - Sort buffer: 1% per connection
    - Join buffer: 1% per connection
    - Tmp table size: 3%
    - Max connections: RAM_MB / 4, capped 50–500
    """
    innodb_buf = int(ram_mb * 0.70)
    key_buf    = max(64,  int(ram_mb * 0.05))
    qry_cache  = max(32,  int(ram_mb * 0.05))
    sort_buf   = max(4,   int(ram_mb * 0.01))
    join_buf   = max(4,   int(ram_mb * 0.01))
    tmp_tbl    = max(32,  int(ram_mb * 0.03))
    max_conn   = min(500, max(50, ram_mb // 4))

    # InnoDB pool instances: 1 per 1GB of buffer pool, max 8
    pool_instances = min(8, max(1, innodb_buf // 1024))

    return {
        "innodb_buffer_pool_size":      f"{innodb_buf}M",
        "innodb_buffer_pool_instances": str(pool_instances),
        "innodb_log_file_size":         "256M",
        "innodb_flush_log_at_trx_commit": "2",
        "innodb_file_per_table":        "1",
        "innodb_flush_method":          "O_DIRECT",
        "key_buffer_size":              f"{key_buf}M",
        "query_cache_size":             f"{qry_cache}M",
        "query_cache_type":             "1",
        "sort_buffer_size":             f"{sort_buf}M",
        "join_buffer_size":             f"{join_buf}M",
        "tmp_table_size":               f"{tmp_tbl}M",
        "max_heap_table_size":          f"{tmp_tbl}M",
        "max_connections":              str(max_conn),
        "thread_cache_size":            str(min(100, max_conn // 5)),
        "slow_query_log":               "1",
        "slow_query_log_file":          "/var/log/mysql/slow.log",
        "long_query_time":              "1",
    }


def write_db_tuning_config(buffers: dict) -> None:
    """Write MariaDB tuning config to /etc/otp-gateway/db_tuning.cnf."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    lines = [
        "[mysqld]",
        "# ─────────────────────────────────────────────────────",
        "# Auto-generated by otp-gateway system_detect.py",
        f"# Generated: {datetime.utcnow().isoformat()}",
        "# DO NOT EDIT MANUALLY — re-run system_detect.py",
        "# ─────────────────────────────────────────────────────",
        "",
        "# Character set",
        "character-set-server = utf8mb4",
        "collation-server = utf8mb4_unicode_ci",
        "",
        "# Performance buffers (auto-calculated from detected RAM)",
    ]
    for key, val in buffers.items():
        lines.append(f"{key} = {val}")

    lines += [
        "",
        "# Networking",
        "bind-address = 127.0.0.1",
        "skip-name-resolve",
        "",
        "# Binary logging (for replication / point-in-time recovery)",
        "log-bin = /var/log/mysql/mysql-bin",
        "binlog_format = ROW",
        "expire_logs_days = 7",
    ]

    DB_TUNING_OUT.write_text("\n".join(lines) + "\n")
    print(f"[system_detect] DB tuning config written to {DB_TUNING_OUT}")


def main():
    ram_mb = get_total_ram_mb()
    buffers = calc_db_buffers(ram_mb)

    profile = {
        "generated_at":    datetime.utcnow().isoformat() + "Z",
        "ip_address":      get_primary_ip(),
        "os_version":      get_os_version(),
        "cpu":             get_cpu_info(),
        "total_ram_mb":    ram_mb,
        "available_ram_mb": get_available_ram_mb(),
        "disks":           get_disks(),
        "db_buffers":      buffers,
    }

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    PROFILE_OUT.write_text(json.dumps(profile, indent=2) + "\n")
    write_db_tuning_config(buffers)

    print(json.dumps(profile, indent=2))
    print(f"\n[system_detect] Profile saved to {PROFILE_OUT}")
    print(f"[system_detect] Include db_tuning.cnf in /etc/mysql/conf.d/ for auto-tuning")


if __name__ == "__main__":
    main()
