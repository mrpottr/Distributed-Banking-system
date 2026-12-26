# Trivault — Distributed Banking System

![Python](https://img.shields.io/badge/Python-3.13%2B-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=111827)
![gRPC](https://img.shields.io/badge/gRPC-3--tier-244C5A?logo=grpc&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite&logoColor=white)

Trivault is a three-tier distributed banking application. Its React client provides account registration, sign-in, balance checks, deposits, withdrawals, transfers, fee previews, transfer tracking, and session activity. The application and database tiers communicate through gRPC, with SQLite providing persistent storage.

```mermaid
flowchart LR
    Browser["🌐 Browser\nReact + Vite UI"] -->|"HTTP /api"| Gateway["🔀 BC Client Gateway\nHTTP → gRPC"]
    Gateway -->|"gRPC :50051"| Banking["🏦 Application Server\nBanking rules + sessions"]
    Banking -->|"gRPC :50052"| Database["🗄️ Database Server\nPersistence service"]
    Database --> Storage[("SQLite\nbanking.db")]

    classDef client fill:#0B3438,stroke:#5FBFA3,color:#F4F7F6
    classDef service fill:#1B5C60,stroke:#E0BC68,color:#F4F7F6
    classDef data fill:#F4F7F6,stroke:#1B5C60,color:#0B3438
    class Browser client
    class Gateway,Banking,Database service
    class Storage data
```

## Current development state

| Area | Current implementation |
| --- | --- |
| Frontend | React + Vite implementation of the original `trivault.html` UI, preserving its visual design and interactions. |
| Client integration | `bc_client/gateway.py` adapts the frontend’s HTTP API to the existing Banking Service gRPC API. |
| Application tier | Python gRPC service on `127.0.0.1:50051`. Handles authentication, sessions, banking rules, fees, and transfers. |
| Data tier | Python gRPC service on `127.0.0.1:50052`. Stores accounts and transfers in `banking.db`. |
| Security | Per-user salted `scrypt` password hashes, constant-time password comparison, 10-minute session tokens, and invalid transaction-value rejection. |

## Features

- Open an account and sign in.
- View, hide, and refresh the available balance.
- Deposit, withdraw, and transfer funds.
- See calculated transaction fees before confirmation.
- Track transfers using their transfer IDs.
- View and export current-session activity.
- Automatic sign-out after 10 minutes of inactivity.

## Security and validation

```mermaid
flowchart TD
    Request["Request received"] --> Auth{"Valid session token?"}
    Auth -- No --> Reject["Reject request"]
    Auth -- Yes --> Amount{"Finite amount\nand greater than zero?"}
    Amount -- No --> Reject
    Amount -- Yes --> Rules["Apply balance and fee rules"]
    Rules --> Persist["Persist through database gRPC service"]

    Password["New password"] --> Hash["Random salt + hashlib.scrypt"]
    Hash --> Store["Store only the password hash"]
    Login["Login password"] --> Verify["Derive scrypt key + hmac.compare_digest"]
    Verify --> Auth
```

- Passwords are stored as salted `hashlib.scrypt` records, never plaintext.
- Existing plaintext account records are upgraded to password hashes when the database server starts.
- Login rejects empty, missing, malformed, and incorrect stored passwords.
- New account passwords must be at least 12 characters long.
- Deposits, withdrawals, transfers, and submitted transfers reject zero, negative, `NaN`, and infinite amounts.
- Initial balances must be finite and cannot be negative.

## Project structure

```text
Distributed-Banking-system/
├── bc_client/
│   ├── src/                  # React entry point and Trivault mount
│   ├── gateway.py            # HTTP-to-gRPC adapter
│   ├── trivault.html         # Original UI source
│   └── package.json          # Vite scripts and frontend dependencies
├── application_server/
│   ├── banking_process.py    # Banking gRPC service
│   └── fee_calculator.py     # Tiered fee rules
├── database_server/
│   └── bdb_server.py         # SQLite-backed database gRPC service
├── proto/                    # Protocol Buffer service definitions and stubs
├── banking.db                # SQLite database
└── requirements.txt          # Python dependencies
```

## Run locally

### 1. Install dependencies

```powershell
python -m pip install -r requirements.txt
cd bc_client
npm install
cd ..
```

### 2. Start the services

Open four PowerShell terminals in the repository root and run these commands in order.

```powershell
# Terminal 1 — database tier
python database_server/bdb_server.py
```

```powershell
# Terminal 2 — application tier
python application_server/banking_process.py
```

```powershell
# Terminal 3 — frontend API gateway
python bc_client/gateway.py
```

```powershell
# Terminal 4 — React development server
cd bc_client
npm run dev
```

Open the Vite address printed in Terminal 4, normally [http://localhost:5173](http://localhost:5173).

## Development checks

```powershell
# Build the React frontend
cd bc_client
npm run build

# Check the Python service modules
cd ..
python -m py_compile application_server/banking_process.py database_server/bdb_server.py
```

## Ports

| Service | Address |
| --- | --- |
| React/Vite frontend | `http://localhost:5173` |
| Client API gateway | `http://127.0.0.1:8080` |
| Banking gRPC service | `127.0.0.1:50051` |
| Database gRPC service | `127.0.0.1:50052` |
