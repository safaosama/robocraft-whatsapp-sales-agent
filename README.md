# MIRAS WhatsApp Sales Agent

A WhatsApp-based sales assistant for a clothing boutique. The agent understands customer messages in Jordanian Arabic, collects missing order details, checks product availability and prices, prepares a draft PDF invoice, and sends the order to the store owner for an explicit decision.

**The owner remains in control:** the agent does not confirm an order or deduct stock before the owner approves it through the WhatsApp approval button.

> **Project status:** This repository contains an integrated prototype. Gemini understanding, Google Sheets inventory operations, PDF invoice generation, and the WhatsApp approval flow are implemented in code. Live WhatsApp operation requires Meta credentials and webhook configuration. Review the limitations and test instructions below before using a live or production data source.

## Demo Video

▶️ **Watch the demo (includes the owner approval step):** https://youtu.be/YOUR_VIDEO_ID
---

## 1. The Problem

A small clothing business receives customer requests through WhatsApp. Handling every question and order manually takes time and can lead to missed details, stock mistakes, and inconsistent invoices.

## 2. The Solution

MIRAS supports the order workflow while keeping the final decision with the store owner:

1. Understand the customer's message and identify the intent.
2. Ask for missing order details one question at a time.
3. Check the requested product, colour, size, quantity, and price against inventory.
4. Offer available alternatives from the inventory records when the requested variant is unavailable.
5. Calculate the order total and generate a draft PDF invoice.
6. Send the draft and order summary to the owner with **Approve** and **Reject** buttons.
7. After approval, check stock again, deduct it, record the final invoice, and send the customer a confirmation.

A pending order and draft invoice are recorded for review before approval. However, the order is not marked as approved, the customer is not sent a final confirmation, and stock is not deducted until the owner approves it.

---

## 3. End-to-End Workflow

```text
Customer sends a WhatsApp message
              |
              v
       app.py - Webhook
              |
       Validate signature
       Ignore duplicate message IDs
              |
              v
      bot.py + agent.py
              |
       extract.py + Gemini
       Understand intent and details
              |
       +------+----------------------+
       |                             |
       v                             v
 Missing details / question     Complete order
       |                             |
 Ask customer or answer              v
                              stock.py - Check stock
                                     |
                         +-----------+-----------+
                         |                       |
                         v                       v
                    Unavailable               Available
                         |                       |
                Offer stock-based               v
                  alternatives             invoice.py
                                                |
                                         Draft PDF invoice
                                                |
                                                v
                                      Save pending order
                                      Send draft to owner
                                      Send approval buttons
                                                |
                                                v
                                        Owner decision
                                         /          \
                                     Reject        Approve
                                       |              |
                                       v              v
                                Record rejection   Re-check stock
                                No stock deduction  Deduct stock
                                                   Record final invoice
                                                   Send customer invoice
```

### Approval rules

- Only the owner phone number configured in `.env` can make an approval decision.
- A normal text message such as “Approved” is not an approval. The owner must press the interactive button.
- Each button is associated with an action, order ID, and order version.
- The first valid decision is accepted. Repeated clicks are rejected.
- A rejected order is recorded as rejected; no stock deduction or final customer invoice is performed.
- Approval and execution events are recorded in SQLite and/or Google Sheets.

---

## 4. Main Components

| File | Responsibility |
|---|---|
| `app.py` | FastAPI webhook endpoints. Verifies Meta's webhook subscription, optionally validates request signatures, ignores duplicate message IDs, and routes incoming messages. |
| `bot.py` | Main application coordinator. Connects the conversation agent, stock operations, invoice generation, approval flow, and WhatsApp messaging. Run the server with `uvicorn bot:app --port 8000`. |
| `agent.py` | Conversation logic. Maintains each customer's in-memory conversation state, asks for missing details, merges short answers, and decides whether to reply, ask a question, escalate, or continue to stock checking. |
| `extract.py` | Uses Gemini to understand Jordanian Arabic messages and return structured JSON. Loads the product catalogue and allowed colours from `Database_FINAL.xlsx`, then validates and normalizes extracted fields. |
| `stock.py` | Google Sheets integration. Reads inventory, prices, alternatives, and delivery fees; records pending orders; and records stock movements and deductions after approval. |
| `approval.py` | Sends draft invoices and approval buttons to the owner, validates owner decisions, rejects stale or repeated decisions, and calls the registered approval/rejection handlers. |
| `invoice.py` | Validates order data, calculates totals, and generates Arabic draft and final PDF invoices. |
| `whatsapp.py` | WhatsApp Cloud API client for text messages, PDF documents, and interactive buttons. Supports a local mock mode when the required WhatsApp credentials are absent. |
| `store.py` | SQLite persistence for pending order versions, approval events, and processed WhatsApp message IDs. |
| `config.py` | Loads environment variables and centralizes WhatsApp, owner, API, and database configuration. |
| `run_tests.py` | Runs a subset of the message-understanding test set through Gemini and compares selected extracted fields with expected values. |
| `test_flow.py` | Runs an end-to-end test with WhatsApp mocked, while using the configured Gemini API and Google Sheet. It creates a test order and can deduct real stock from the connected sheet. |
| `Database_FINAL.xlsx` | Project workbook containing the product catalogue, inventory, settings, order-related sheets, and 100 synthetic test messages. |
| `DATA_SOURCE.md` | Describes the dataset and its synthetic-data status. |
| `.env.example` | Template for environment variables. Copy it to `.env` and add your own credentials. |

---

## 5. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Application logic and orchestration |
| FastAPI + Uvicorn | Webhook server |
| Gemini API (`google-genai`) | Message understanding and structured extraction |
| Google Sheets API (`gspread`) | Live inventory, order, invoice, and stock-movement records |
| WhatsApp Cloud API | Customer messaging and owner approval buttons |
| SQLite | Local order state, approval log, and duplicate-message protection |
| ReportLab | PDF invoice generation |
| `arabic-reshaper` + `python-bidi` | Arabic shaping and right-to-left text display |
| OpenPyXL | Reading the local Excel catalogue and test workbook |
| ngrok or Cloudflare Tunnel | Public HTTPS endpoint for local webhook development |

### Gemini models

The code uses these defaults unless overridden in `.env`:

- Main model: `gemini-3.5-flash-lite`
- Fallback model: `gemini-2.5-flash`

The extraction function retries failed requests and uses the fallback model on the final attempt. Model availability and pricing should be checked with Google before deployment.

---

## 6. Data

The project workbook contains synthetic data prepared by the team:

- **40 products:** 10 dresses, 10 abayas, 10 tracksuits, and 10 sets.
- **360 inventory variants:** product, colour, and size combinations.
- **100 synthetic Jordanian Arabic test messages** with expected extraction and workflow outcomes.
- Supporting sheets for settings, orders, order items, approvals, stock movements, invoices, test results, checks, and dashboard views.

The local `Database_FINAL.xlsx` file serves two purposes:

1. `extract.py` reads the product catalogue and allowed colours from the local workbook when the module is loaded.
2. `stock.py` reads and writes live inventory and operational records through the Google Sheets API.

Therefore, keep the local workbook and the Google Sheets copy consistent. Changes to the local product catalogue require restarting the server so that `extract.py` reloads it.

All dataset names, customer phone numbers, addresses, products, inventory quantities, and test messages are synthetic. `DATA_SOURCE.md` notes that the owner phone number used for the demonstration is a real team member's number, used with consent and kept in `.env`.

---

## 7. Requirements

- Python 3.12 or newer.
- A Gemini API key from Google AI Studio.
- A Google Cloud service account with access to the Google Sheet.
- A Google Sheet created from `Database_FINAL.xlsx`.
- Meta WhatsApp Cloud API credentials for live WhatsApp messaging.
- An Arabic-compatible font for PDF invoices. The invoice generator checks several system font locations and prefers `fonts/Amiri-Regular.ttf` when provided.

Install dependencies:

```bash
python -m venv .venv

# Linux / macOS
source .venv/bin/activate

# Windows PowerShell
# .venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
pip install -r requirements.txt
```

---

## 8. Configuration

Create your local environment file:

```bash
cp .env.example .env
```

On Windows, copy `.env.example` to `.env` using File Explorer or PowerShell.

Set the following values in `.env`:

| Variable | Description |
|---|---|
| `GEMINI_API_KEY` | API key used by the Gemini client. |
| `GEMINI_MODEL` | Optional main Gemini model override. |
| `GEMINI_FALLBACK_MODEL` | Optional fallback model override. |
| `GOOGLE_SHEET_ID` | ID of the Google Sheet, found between `/d/` and `/edit` in its URL. |
| `OWNER_PHONE` | Owner's WhatsApp number in international format, digits only and without `+` (for example, `9627XXXXXXXX`). |
| `WHATSAPP_TOKEN` | Meta WhatsApp Cloud API access token. |
| `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp Business phone number ID from Meta. |
| `WHATSAPP_VERIFY_TOKEN` | A verification string that must match the value entered in Meta's webhook settings. |
| `WHATSAPP_APP_SECRET` | Meta app secret used to validate webhook request signatures. |
| `GRAPH_API_VERSION` | Graph API version. Defaults to `v21.0` in `config.py`. |
| `AGENT_DB` | Optional SQLite database path. Defaults to `agent.db` in the project directory. |

**Mock mode:** `config.py` enables mock WhatsApp mode if either `WHATSAPP_TOKEN` or `WHATSAPP_PHONE_NUMBER_ID` is missing. In this mode, outgoing WhatsApp payloads are printed and stored in an in-memory outbox; no messages are sent to Meta.

**Security:** Never commit `.env`, `credentials.json`, access tokens, or service-account keys. The repository's `.gitignore` excludes `.env`, credential JSON files, and local database files. For live use, configure a strong, private `WHATSAPP_VERIFY_TOKEN` and set `WHATSAPP_APP_SECRET`; the current webhook signature check is skipped when the app secret is empty.

---

## 9. Google Sheets Setup

1. Upload `Database_FINAL.xlsx` to Google Drive.
2. Open it as a Google Sheet.
3. Copy the spreadsheet ID from its URL and set `GOOGLE_SHEET_ID` in `.env`.
4. In Google Cloud Console, enable the Google Sheets API and create a service account.
5. Create and download a JSON key for the service account.
6. Save the key in the project root as `credentials.json`.
7. Share the Google Sheet with the service account email and grant it **Editor** access.
8. Keep the original `Database_FINAL.xlsx` in the project root because `extract.py` reads the local catalogue from it.

Optional read-only connection check:

```bash
python stock.py
```

This reads the delivery fee, checks sample variants, and prints alternatives. It does not intentionally write stock changes.

---

## 10. Run the Application

Start the FastAPI application:

```bash
uvicorn bot:app --host 127.0.0.1 --port 8000
```

The webhook endpoints are:

- `GET /webhook` — Meta webhook subscription verification.
- `POST /webhook` — incoming WhatsApp webhook events.

For local development, the server can run with WhatsApp in mock mode. Gemini and Google Sheets still require their own credentials for the complete order flow.

### Connect live WhatsApp

1. Configure the Meta WhatsApp Cloud API app and obtain the access token and phone number ID.
2. Set `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, and `WHATSAPP_APP_SECRET` in `.env`.
3. Start the server.
4. Expose port `8000` through an HTTPS tunnel, for example:

   ```bash
   ngrok http 8000
   ```

5. In Meta's webhook configuration, set the callback URL to:

   ```text
   https://YOUR-PUBLIC-URL/webhook
   ```

6. Enter the same `WHATSAPP_VERIFY_TOKEN` and complete verification.
7. Subscribe the webhook to the `messages` field.
8. Send a test message from an authorized test customer number.

For production, use a stable HTTPS deployment, secure secrets, and Meta's current messaging-window and template requirements.

---

## 11. Testing

### A. Test message understanding

```bash
python run_tests.py
```

This script reads `Messages_TestSet` from the workbook and tests up to 15 non-`New_Order` messages through Gemini. It compares selected extracted fields with the expected values and prints the number of passing cases.

It does **not** run the entire 100-message dataset, and it does not test the full WhatsApp-to-stock workflow.

### B. Test the complete order flow

```bash
python test_flow.py
```

Important:

- WhatsApp is forced into mock mode in this test.
- Gemini is still real and requires a valid `GEMINI_API_KEY`.
- Google Sheets is still real and requires `credentials.json`, `GOOGLE_SHEET_ID`, and Editor access.
- The script creates a pending order and, when approved, deducts one item from the connected inventory sheet.

**Run this test only against a separate test copy of the Google Sheet.** Do not run it against the live business inventory.

### C. Test invoice generation separately

```bash
python invoice.py
```

This creates sample draft and final PDF files in the `invoices/` directory. Ensure an Arabic-compatible font is available.

---

## 12. Example Demo Conversation

A sample order flow:

**Customer:**

```text
بدي عباية مطرزة عنابي مقاس M
```

The agent asks for any missing information, such as the customer's name, city, detailed address, and payment preference.

**Customer:**

```text
اسمي رنا، من إربد، حي الحصن، الدفع كاش
```

The agent checks the requested variant in Google Sheets. If it is available, it calculates the total and creates a draft invoice.

**Owner:**

Receives the order summary and draft PDF, then presses **Approve** or **Reject**.

**After approval:**

The agent checks stock again, records the stock deduction and final invoice, and sends the final invoice to the customer.

---

## 13. Current Scope and Limitations

- The owner makes the final decision. Discounts, complaints, and exchanges are escalated to the owner rather than decided by the agent.
- The owner can approve or reject using the buttons. An owner-edit button or in-chat order-editing workflow is not implemented.
- Normal text from the owner is not treated as an approval decision.
- Payment is recorded as a customer preference (cash or CliQ). The system does not process or verify payments.
- WhatsApp is the implemented customer channel. Instagram integration is not included.
- Customer conversation state in `agent.py` is held in memory. It is not restored after a server restart.
- The product catalogue is loaded from the local Excel workbook when `extract.py` is imported. Restart the server after changing the local catalogue.
- The owner escalation flow sends the owner a notification. A complete owner-to-customer reply workflow for escalated questions is not implemented.
- The approval record is changed to `approved` before the post-approval stock and invoice handler finishes. If execution fails, the system logs the failure and the same approval button cannot simply be used to retry; manual reconciliation is required.
- Google Sheets updates are multiple API writes, not one database transaction. The process-local lock does not coordinate multiple server instances. Production deployment needs stronger concurrency control and recovery handling.
- The webhook signature check is conditional on `WHATSAPP_APP_SECRET` being configured. Do not expose a live endpoint with that value empty.
- The latest recorded `run_tests.py` result in the project notes was 14/15 before a subsequent fix. A full rerun against the configured live Gemini model is still required.

---

## 14. Security and Privacy

- Keep `.env` and `credentials.json` private and out of version control.
- Use a dedicated Google service account and grant access only to the required spreadsheet.
- Set `WHATSAPP_APP_SECRET` so incoming webhook signatures are checked.
- Restrict approval decisions to the configured owner number.
- Use synthetic customer data for development and demonstrations.
- Use a separate test spreadsheet for tests that create orders or deduct stock.
- Protect the SQLite database because it contains pending order details and customer phone numbers.

---

## 15. Project Data Source

See [`DATA_SOURCE.md`](DATA_SOURCE.md) for the data-source statement and privacy notes.
