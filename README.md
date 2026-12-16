# WhatsApp Sales Agent with Human Approval

An AI agent that answers store customers on WhatsApp. It understands the order (Jordanian Arabic), checks real stock, makes a draft PDF invoice, and then **waits for the store owner to approve**. Nothing is saved and no stock is removed before the owner approves.

## The Problem
A clothing store gets orders on WhatsApp. Replying by hand is slow. Customers ask the same questions again and again (colors, sizes, delivery). Stock and invoices also get mistakes when they are copied by hand.

## The Solution
The agent talks to the customer until the order is complete. Then it does real actions:
- It checks the stock in Google Sheets.
- It creates a draft invoice (PDF).
- It sends the summary to the owner with **Approve** and **Reject** buttons.
- After approval only, it removes the stock, saves the order, and sends the final invoice to the customer.

## Full Flow
1. The customer sends a WhatsApp message, for example: "I want a embroidered abaya, burgundy, size M".
2. WhatsApp sends the message to our server through a webhook. Duplicate messages are ignored.
3. **Understanding:** the text goes to the Gemini model together with the product catalog and the stock colors. The model returns JSON with the intent (order, stock question, delivery, price, complaint...), the product, color, size, quantity and missing details.
4. **Missing details:** if the name, city, address or payment is missing, the agent asks one question at a time. It remembers what the customer already said.
5. **Stock check:** when the order is complete, the agent reads the quantity from Google Sheets. If the color is not available, it shows other colors that are in stock for the same size.
6. **Price and invoice:** the agent gets prices from the sheet, adds the delivery fee, and creates a draft PDF invoice in Arabic.
7. **Human approval point:** the owner gets the draft and the order summary with **Approve** and **Reject** buttons.
8. **Decision:** only a button press for that order number and version counts. The first press is used. Any second press is refused.
9. **After approval only:** the agent checks the quantity again, removes the stock once, writes the order and the stock movement to the sheet, and creates the final invoice.
10. **Confirmation:** the customer receives the final invoice on WhatsApp.

### Other Messages
- **Discount, complaint, exchange:** sent to the owner. The agent does not decide these.
- **Delivery question:** the agent answers with the fee from the Settings sheet.
- **Price question:** sent to the owner.
- **Off-topic message** (weather, news): the agent politely says what it can help with.
- **Non-text message** (photo, voice): the agent asks the customer to write the order as text.

## Human Approval Point
- Only the owner's phone number (set in `.env`) can make a decision.
- The buttons are tied to the order number and version. If the order changes after the draft is sent, the old buttons stop working.
- Reject means nothing is done. The decision is logged.

## Tools and What They Do
| Tool | Role in the project |
|---|---|
| **Gemini API** (Google AI Studio) | Understands the customer's message, extracts the order details, and detects the intent. Model: `gemini-3.5-flash-lite`, with a backup model. |
| **Google Sheets API** (gspread + service account) | Reads stock, prices and delivery fee. Writes orders, stock movements and the approval log. |
| **WhatsApp Cloud API** (Meta) | Receives customer messages by webhook. Sends replies, drafts, invoices and buttons. |
| **ReportLab + arabic-reshaper + python-bidi** | Creates the Arabic PDF invoice with correct letters and text direction. |
| **SQLite** | Stores pending orders, the approval log, and the list of messages already processed. |
| **Google Sheets file (`Database_FINAL.xlsx`)** | Main data: catalog, stock, settings, orders, invoices, stock movements. |
| **ngrok or Cloudflare Tunnel** | Gives a public link so WhatsApp can reach the local server during development and demo. |

### Development Tools
Python, pip and venv, FastAPI and Uvicorn (server), python-dotenv, requests, openpyxl (reads the catalog file), VS Code, Git and GitHub, Meta for Developers (WhatsApp app setup), Google Cloud Console (service account), Google AI Studio (Gemini key), and Claude (coding assistant).

## Project Files
| File | What it does |
|---|---|
| `app.py` | FastAPI server. Receives the WhatsApp webhook, checks the signature, and ignores duplicate messages. |
| `whatsapp.py` | Simple client for WhatsApp Cloud API: text, PDF and buttons. Runs in test mode if no token is set. |
| `bot.py` | Main coordinator. Connects understanding, stock, invoice and approval. This is the start point: `uvicorn bot:app`. |
| `agent.py` | Conversation decisions: missing questions, sending to the owner, and remembering the current order for each customer. |
| `extract.py` | Loads the catalog from the Excel file, sends messages to Gemini, matches products, and fills missing fields. |
| `stock.py` | Google Sheets: reads stock and prices, saves pending orders, removes stock after approval, writes logs. |
| `approval.py` | Approval flow: sends the summary and buttons, checks the owner's decision. |
| `invoice.py` | Creates the draft and final invoice PDF. |
| `store.py` | SQLite: pending orders, approval log, duplicate message check. |
| `config.py` | Reads settings from the `.env` file. |
| `run_tests.py` | Runs sample test messages with Gemini and compares the result with the expected answer. |
| `test_flow.py` | Full test from customer message to owner approval, using real Gemini and real Google Sheets. |
| `Database_FINAL.xlsx` | Catalog, stock, settings and test messages. Upload it to Google Sheets. |
| `DATA_SOURCE.md` | Data source statement. |

## Requirements
- Python 3.12 or newer
- A Gemini API key
- A Google service account file (`credentials.json`) and a Google Sheet shared with it (Editor access)
- A WhatsApp Cloud API app from Meta (only for live WhatsApp)
- Arabic font `Amiri-Regular.ttf` inside a `fonts/` folder (free from Google Fonts)
- ngrok or Cloudflare Tunnel (only for live WhatsApp)

## Setup Step by Step

### 1. Install
```bash
python -m venv venv
source venv/bin/activate        # on Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Settings
Copy `.env.example` to `.env` and fill in the values:
- `GEMINI_API_KEY`: your Gemini key.
- `GOOGLE_SHEET_ID`: the part between `/d/` and `/edit` in the sheet link.
- `OWNER_PHONE`: the owner's phone number with country code and without `+` (example: `962790000000`).
- `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`: from your Meta app settings. **If the token is empty, the agent runs in test mode**: messages are printed in the terminal and not sent.
- `WHATSAPP_VERIFY_TOKEN`: any text you choose. Enter the same text in Meta when you set up the webhook.
- `GEMINI_MODEL` and `GEMINI_FALLBACK_MODEL` (optional): main and backup model names.

Never upload `.env` to GitHub.

### 3. Google Sheet and Service Account
1. Upload `Database_FINAL.xlsx` to Google Drive and open it as a Google Sheet. Copy its ID from the link.
2. In Google Cloud Console, create a service account, download its key as JSON, rename it `credentials.json`, and put it in the project folder.
3. Share the sheet with the service account email, with **Editor** access.
4. Read-only check: `python stock.py`.

### 4. Font
Put `Amiri-Regular.ttf` inside a `fonts/` folder in the project. Without it, the invoice file will not start.

### 5. Start the Server
```bash
uvicorn bot:app --port 8000
```

### 6. Connect WhatsApp (live mode)
1. Start a public tunnel to port 8000, for example `ngrok http 8000`.
2. In the Meta app webhook settings, enter `https://YOUR-URL/webhook` and the same `WHATSAPP_VERIFY_TOKEN`. Then verify.
3. Subscribe to the `messages` field.
4. Send a message from a test customer number. The owner will receive the draft and the approve/reject buttons.

### 7. Full Test Without WhatsApp
```bash
python test_flow.py
```
This simulates a customer order, then presses "Approve" for the owner. It uses real Gemini and the real sheet, so **run it on a test copy of the sheet**. It writes an order and removes one item from stock.

### 8. Understanding Test
```bash
python run_tests.py
```
Runs 15 messages from the `Messages_TestSet` sheet and compares the result with the expected answers. Results can change a little between runs because of model load.

## Ready Demo Case
| Step | Customer sends | Expected result |
|---|---|---|
| 1 | `بدي عباية مطرزة عنابي مقاس M` (I want an embroidered abaya, burgundy, size M) | The agent asks for the name |
| 2 | `اسمي رنا، من إربد، حي الحصن، الدفع كاش` (My name is Rana, from Irbid, Al-Hisn district, pay cash) | The owner gets the draft and the approve/reject buttons |
| 3 | (Owner presses **Approve**) | The customer gets the final invoice, and one item is removed from stock in the sheet |

More messages to try:
- `بدي فستان ستان كلاسيك كحلي مقاس M` ← if not in stock, shows other colors in stock for the same size.
- `بدي فستان سودا ميديوم` ← asks which dress exactly, and shows options from the catalog.
- `في عندكم أحمر؟` ← says red is not available and shows the colors in stock.
- `بتعملوا خصم لو أخذت 3 قطع؟` ← sent to the owner.
- `قديش التوصيل لعمّان؟` ← answers with the delivery fee from Settings.
- `شو الطقس اليوم؟` ← politely says it cannot help with that.

## Limits
- The final decision is always human. The agent does not decide discounts, complaints or exchanges.
- The agent cannot change an order after the draft is sent. Only approve or reject is available.
- Stock and orders are read and written in the sheet. The catalog (products and colors) is read from the local Excel file when the server starts, so restart the server after changing the catalog.
- Payment: only the customer's choice (cash or CliQ) is saved. No payment is processed.

## Status
**Done:**
- Understanding Jordanian Arabic messages and extracting the order, with one-by-one questions for missing details.
- Real stock check from Google Sheets, and alternative colors when a color is out of stock.
- Orders with several items, and remembering the current order during side questions.
- Arabic draft and final PDF invoices.
- Human approval with WhatsApp buttons, duplicate protection, and old buttons disabled after changes.
- One-time stock removal after approval, with each movement logged.
- Temporary error handling: the customer is not asked to resend, and the owner is informed of the error.

**Not done yet:**
- Owner editing an order before approval.
- Payment confirmation or any payment processing.
- Channels other than WhatsApp (for example Instagram).
- Catalog changes without restarting the server.
- The last full `run_tests.py` run was 14 out of 15. A fix was made after that, and the full test has not been run again on the real model yet.

## Data
All data is synthetic and was created by the team: the catalog, the stock, the test messages, and the names, phone numbers and addresses. There is no real personal data. See `DATA_SOURCE.md` for details.

## Security
- Keys and tokens are kept only in `.env` and `credentials.json`. Both are excluded from the repository by `.gitignore`.
- When `WHATSAPP_APP_SECRET` is set, the webhook checks Meta's signature on each request.
- Only the registered owner's number can approve or reject orders.