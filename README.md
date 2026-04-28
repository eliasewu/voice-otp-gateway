# 🔊 Multi-Language Voice OTP Gateway

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-green.svg)](https://python.org)
[![Debian 12](https://img.shields.io/badge/OS-Debian%2012-red.svg)](https://debian.org)
[![Asterisk](https://img.shields.io/badge/Telephony-Asterisk-orange.svg)](https://asterisk.org)
[![Kannel](https://img.shields.io/badge/SMS_GW-Kannel-purple.svg)](https://kannel.org)

A production-grade, multi-language Voice OTP (One-Time Password) delivery system built on **Debian 12**, **Asterisk**, **Kannel**, and **MariaDB/PostgreSQL**. Converts incoming OTP SMS messages into voice calls with dual-language audio playback and strict DLR (Delivery Receipt) tracking.

---

## 🌍 Supported Languages (extendable)

| Country Code | Language | Sound Dir |
|---|---|---|
| +880 | Bengali (বাংলা) | `/sounds/bn/` |
| +971 | Arabic (عربي) | `/sounds/ar/` |
| +91 | Hindi (हिंदी) | `/sounds/hi/` |
| +1 / +44 | English | `/sounds/en/` |

---

## 🏗️ Architecture

```
External Client (SMPP/HTTP)
        │
        ▼
   Kannel Gateway  (port 2775 SMPP)
        │  sms-service triggers
        ▼
   FastAPI Middleware  (port 8000)
        │  Resolves language, builds audio sequence
        ▼
   Asterisk AMI  (port 5038)
        │  Originates call via SIP Trunk
        ▼
   PSTN / Mobile Network
        │
        ▼
   DLR Manager  (T+10s, every 4s, max 120s)
        │
        ▼
   DLR Callback → External Client
```

### Audio Playback Sequence
```
[Local Greeting] + [Local Digits] + [English Greeting] + [English Digits]
```

---

## 📦 Stack

| Component | Role |
|---|---|
| **Debian 12 (Bookworm)** | Host OS |
| **Asterisk 21** | VoIP / telephony engine |
| **Kannel** | SMS gateway (SMPP inbound) |
| **FastAPI + Uvicorn** | REST API / admin panel backend |
| **MariaDB / PostgreSQL** | Call logs, language routing, metrics |
| **Nginx** | Reverse proxy + TLS termination |
| **Redis** | Routing mode cache (auto/manual) |

---

## 🚀 Quick Start

### 1. Clone & Configure
```bash
git clone https://github.com/elias-ewu/voice-otp-gateway.git
cd voice-otp-gateway
cp config/.env.example config/.env
# Edit config/.env with your DB credentials, JWT secret, SIP trunk info
```

### 2. Run System Detection (auto-configures DB buffers)
```bash
sudo python3 scripts/system_detect.py
# Outputs: /etc/otp-gateway/system_profile.json
#          /etc/otp-gateway/db_tuning.cnf
```

### 3. Install All Dependencies
```bash
sudo bash scripts/install_all.sh
```

### 4. Apply Database Schema
```bash
mysql -u root -p otp_gateway < db/schema.sql
```

### 5. Start Services
```bash
sudo systemctl start mariadb asterisk kannel
sudo systemctl enable --now otp-gateway
```

### 6. Access Admin Panel
```
https://your-domain.com/admin
Default credentials: admin / (set in config/.env)
```

---

## 📁 Project Structure

```
voice-otp-gateway/
├── main.py                    # FastAPI entrypoint
├── config/
│   ├── .env.example           # Environment variables template
│   └── settings.py            # Pydantic settings loader
├── routers/
│   ├── auth.py                # JWT login/logout
│   ├── language.py            # Language mapping CRUD
│   ├── greeting.py            # WAV upload & assignment
│   ├── test_call.py           # Direct test call trigger
│   └── metrics.py             # System dashboard data
├── services/
│   ├── asterisk_ami.py        # AMI originate & status
│   ├── dlr_manager.py         # 120s/4s DLR query loop
│   └── audio_builder.py       # Digit sequence builder
├── scripts/
│   ├── system_detect.py       # Startup auto-detection
│   └── install_all.sh         # Full dependency installer
├── agi-bin/
│   └── build_sequence.agi     # Asterisk AGI script
├── db/
│   └── schema.sql             # MariaDB/PostgreSQL schema
├── asterisk/
│   └── extensions.conf        # Asterisk dialplan
├── kannel/
│   └── kannel.conf            # Kannel SMS gateway config
├── sounds/
│   ├── en/digits/             # English digit WAVs (0-9, a-z)
│   ├── bn/digits/             # Bengali digit WAVs
│   ├── ar/digits/             # Arabic digit WAVs
│   └── hi/digits/             # Hindi digit WAVs
└── .github/workflows/
    └── ci.yml                 # GitHub Actions CI
```

---

## ⚙️ DLR Timing Rules

| Event | Time |
|---|---|
| Call initiated | T + 0s |
| First DLR poll | T + 10s |
| Subsequent polls | Every 4 seconds |
| Timeout / give up | T + 120s |
| Max retries (BUSY/NO_ANSWER) | 2 retries (3 total attempts) |

---

## 🔒 Security Notes

- JWT tokens expire after 8 hours
- All DB connections bind to `127.0.0.1` only
- Asterisk AMI restricted to localhost
- WAV uploads validated (magic bytes + sox conversion to 8kHz PCM)
- Rate limiting on test-call endpoint (10 req/min per IP)
- UFW firewall rules included in `scripts/install_all.sh`

---

## 📜 License

MIT License — see [LICENSE](LICENSE)

---

## 👤 Author

**elias-ewu** — Multi-Language Voice OTP Gateway
