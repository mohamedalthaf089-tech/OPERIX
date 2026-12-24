# OPERIX — Enterprise Operations & Industrial Intelligence Platform

**Optimize. Connect. Operate.**

OPERIX is a full-stack enterprise operations management platform built with **FastAPI + SQLite** and **React + TypeScript + Tailwind CSS + Recharts**.

## First-Time Setup

Needs Python 3.11 or newer and Node.js. Run these once on each computer, from the project folder. `backend/.venv` and `frontend/node_modules` don't work when copied from another computer; these commands rebuild them.

```bash
python3.12 -m venv --clear backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
npm --prefix frontend ci
```

## Quick Start

Run the backend and the frontend in two separate terminals.

### 1. Start the Backend (FastAPI)
```bash
cd backend
.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000 --reload --timeout-graceful-shutdown 1
```

Without `--timeout-graceful-shutdown 1`, the backend hangs when it restarts while the app is open in a browser.

### 2. Start the Frontend (Vite + React)
```bash
cd frontend
npm run dev
```

Open `http://localhost:5173` in your browser.

## Demo Role Credentials

| Role | Email | Password |
| :--- | :--- | :--- |
| Administrator | `admin@operix.io` | `OperixAdmin!2026` |
| Manager | `manager@operix.io` | `OperixManager!2026` |
| Staff | `staff@operix.io` | `OperixStaff!2026` |

These passwords are public, and the sign-in page fills them in. See [Before Putting OPERIX Online](#before-putting-operix-online).

## What Each Role Can Do

- **Staff:** Overview without money and order figures, Inventory, Customers, Employees and Notifications. They can move stock, add and update customers, and check people in and out at that moment.
- **Manager:** also Supply Chain, Analytics and Reports. They can add products, employees, suppliers and orders, edit products and orders, and correct attendance for any day up to today.
- **Administrator:** also Settings, where roles and access are set. They can delete products too.

The backend checks this on every request; it doesn't rely on the screens hiding things.

## Accounts and Passwords

- **New accounts:** anyone can ask for one with "Create new account". It is always staff and can't sign in until an administrator opens Settings, sets its role and allows access.
- **Forgotten passwords:** "Forgot password?" creates a code that works once, for 30 minutes. The app has no email server, so the code only appears in the terminal where the backend runs. Give it only to the person who owns the account.
- **Wrong passwords:** after five in a row, that computer has to wait 15 minutes before trying that account again. Restarting the backend clears the count.

## Amounts

Type amounts in the currency chosen at the top of the page. They are stored in US dollars and converted with the fixed rates in `frontend/src/currency.tsx`. CSV files are always in US dollars.

## Demo on Vercel

`vercel.json` makes Vercel build the page from `frontend` and run the backend from `backend`. Import the repository with the top folder as Root Directory. No other settings are needed.

This is a demo, not a place for real data:

- Vercel keeps no files, so OPERIX goes back to the starting data whenever Vercel restarts the backend. Visitors at the same moment may also see different data.
- Anyone can sign in as administrator with the public passwords and read what others type in, such as sign-ups and contact messages.
- Times are Indian Standard Time (`backend/hosting.py`).

To keep data, run the backend on a server with a disk that stays, or move the data to an online database.

## Before Putting OPERIX Online

- Create your own administrator account, then remove access for the three demo accounts in Settings.
- Use https. Otherwise passwords can be read on their way to the server.
- Send reset codes by email instead of printing them in the terminal (`forgot_password` in `backend/main.py`).
- If a proxy on another computer stands in front of the backend, let it send `X-Forwarded-For` and start uvicorn with `--forwarded-allow-ips` set to the proxy's address. Otherwise everyone shares one limit for wrong passwords.

## Testing

```bash
backend/.venv/bin/pytest backend/tests/test_operix_api.py -v
npm --prefix frontend run build
```

## Credits

Heading font: BubbledotICG-FinePos from [Web Fonts](http://www.onlinewebfonts.com/fonts), licensed under CC BY 4.0. The license asks for this credit on the website too if you publish it.
