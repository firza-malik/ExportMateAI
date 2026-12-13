
# ExportMate AI 🌍

**Discover Global Buyers. Research Smarter. Export Further.**

🚀 **Live Demo:** [Launch ExportMate AI](https://exportmateai-k2prvwbvtltqclj4ykvkxr.streamlit.app/)

[![Streamlit App](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://exportmateai-k2prvwbvtltqclj4ykvkxr.streamlit.app/)

ExportMate AI is an AI-powered buyer discovery and research agent designed to help Pakistani exporters identify potential international B2B buyers.

It combines live web research through [Olostep](https://www.olostep.com), automated company website scraping, data cleaning, explainable AI-based buyer analysis, and personalized email draft generation.

Instead of spending hours manually researching international companies, exporters can use ExportMate AI to discover, evaluate, and prioritize potential business opportunities from one dashboard.

> Built for a 24-hour AI Agent Hackathon.

---

## 🎯 Problem Statement

Pakistani exporters in industries such as textiles, sports goods, surgical instruments, and leather often spend considerable time searching for international buyers.

Finding relevant retailers, wholesalers, distributors, and importers can be difficult because:

- Company information is scattered across multiple websites.
- Manual research is time-consuming.
- It is difficult to distinguish potential buyers from suppliers and marketplaces.
- Business contact information may be incomplete.
- Exporters need a reliable way to prioritize companies before outreach.

## 💡 Our Solution

ExportMate AI simplifies international buyer research through an automated AI-powered workflow.

The user enters a product, target country, buyer types, and business description. The system then researches relevant companies, evaluates their potential relevance, and generates personalized outreach email drafts.

**Our approach is evidence-first:** the system identifies potential buyers, not confirmed customers.

Every result is presented as **Potential Buyer (Unverified)** until independently verified by the exporter.

---

## ⚙️ How ExportMate AI Works

1. **Discover Potential Buyers**  
   Uses Olostep Search API to find relevant international company websites based on the selected product, country, and buyer types.

2. **Clean Search Results**  
   Removes duplicate records and filters irrelevant websites, including marketplaces, directories, and social platforms.

3. **Research Company Websites**  
   Uses Olostep Scrape API to retrieve publicly available website content and identify relevant business information.

4. **Extract Business Contacts**  
   Extracts publicly available generic business email addresses and phone numbers where available.

5. **Analyze Buyer Relevance**  
   Uses an LLM to assess company relevance based on product, buyer type, country, and supporting evidence.

6. **Calculate Explainable Scores**  
   Our Python application calculates the final score from structured criteria rather than allowing the LLM to choose the score.

7. **Verify Evidence**  
   Checks evidence quotes against the actual scraped page text before marking them as verified.

8. **Generate Outreach Emails**  
   Creates personalized email drafts for human review. Emails are never sent automatically.

9. **Export Research Results**  
   Allows users to download researched company information and results as CSV files.

---

## 🚀 Key Features

### 1. International Buyer Discovery
- Live web search through Olostep.
- Product- and country-based research.
- Multiple buyer types, including wholesalers and distributors.
- Company website discovery.

### 2. Automated Company Research
- Website scraping and content extraction.
- Duplicate removal and data cleaning.
- Filtering of irrelevant websites.
- Public business contact extraction.

### 3. Explainable Buyer Scoring

Each potential buyer receives a score from 0 to 100.

| Evaluation Criteria | Maximum Points |
|---|---:|
| Product Match | 40 |
| Buyer Type Match | 25 |
| Target Country Match | 20 |
| Evidence Quality | 15 |
| **Total** | **100** |

The score is calculated by application code using structured analysis results.

### 4. Buyer Match Categories

Companies are classified into four categories:

- **Highly Relevant:** Strong alignment with the exporter's requirements.
- **Potentially Relevant:** Some meaningful evidence of buyer relevance.
- **Weak Match:** Limited alignment with the requested criteria.
- **Insufficient Evidence:** Not enough reliable information to assess the company.

### 5. Supplier and Marketplace Detection
- Identifies potential suppliers and manufacturers.
- Detects marketplaces and directories.
- Applies score restrictions to unsuitable company roles.
- Prevents inappropriate email draft generation.

### 6. Evidence-Based Research
- Supporting evidence is linked to source websites.
- Evidence quotes are marked verified only when found in the scraped page text.
- Missing information is displayed as "Not Found".
- Research results remain traceable through source links.

### 7. AI Email Generation
- Generates personalized business outreach drafts.
- Uses available company information and verified evidence.
- Supports editable email drafts.
- Includes placeholders for sender details.
- Requires human review before sending.

### 8. Interactive Streamlit Dashboard

The application includes:

| Dashboard Section | Purpose |
|---|---|
| Dashboard | Research overview |
| Find Buyers | Search for international companies |
| Buyer Research Results | View analyzed companies |
| Buyer Details | Inspect individual company research |
| Email Generator | Create and edit outreach drafts |
| Research History | Review previous research |
| Security & Privacy | Understand application safeguards |

### 9. CSV Export
- Download research results.
- Preserve source links.
- Apply CSV formula-injection protection.

---

## 🔎 Find Buyers: Search Limits

Each selected buyer type starts one Olostep search.

Based on our tests:

- Approximately **15 Olostep credits per search**.
- Maximum **4 searches per research run**.
- Maximum **10 page scrapes per research run**.

For example, selecting Wholesalers and Distributors starts two separate searches.

Actual credit consumption may vary depending on API usage and provider changes.

---

## 🏗️ System Architecture

The application follows a modular architecture that separates the user interface, research workflow, data processing, AI analysis, and security functions.

```text
                 Streamlit UI
                   app.py
                     |
                     v
              Input Validation
              utils/validators.py
                     |
                     v
             Pydantic Data Models
              models/schemas.py
                     |
                     v
             Lead Finder Agent
             agent/lead_finder.py
                     |
              +------+------+
              |             |
              v             v
         Olostep API    Security Service
         Search/Scrape  SSRF Protection
              |
              v
        Company Website Data
              |
              v
       Data Cleaning & Contact
            Extraction
              |
              v
         Buyer Analyzer
        agent/buyer_analyzer.py
              |
              v
          LLM Service
       services/llm_service.py
              |
              v
       Application Scoring
       & Evidence Verification
              |
              v
        Email Generator
       agent/email_generator.py
              |
              v
       +------+-------+------+
       |              |      |
       v              v      v
     Results        Emails  CSV Export
```

**Important design principle:** The LLM acts as an untrusted evaluator, not an autonomous decision-maker. Application code validates its response, computes the final score, and checks evidence.

---

## 🔗 Olostep API Integration

ExportMate AI uses Olostep for live company discovery and website research.

| Operation | API Endpoint | Purpose |
|---|---|---|
| Search | `POST /v1/searches` | Discover relevant company websites |
| Scrape | `POST /v1/scrapes` | Retrieve website content as Markdown |

The implementation uses response fields confirmed through actual API test runs in `test_olostep.py`.

For API changes and updated specifications, refer to the official [Olostep Documentation](https://docs.olostep.com).

---

## 🛠️ Technology Stack

| Technology | Role |
|---|---|
| Python | Core application logic |
| Streamlit | Interactive web dashboard |
| Olostep API | Live web search and website scraping |
| Gemini / Compatible LLM API | Company analysis and email generation |
| Pandas | Data cleaning and CSV processing |
| Requests / HTTPX | API communication |
| Pydantic | Structured data validation |
| SQLite | Optional research history storage |
| Pytest | Automated testing |

---

## 💻 Installation and Setup

### Prerequisites

- Python 3.11
- Git
- Olostep API key
- API key from a supported LLM provider

### 1. Clone the Repository

```powershell
git clone YOUR_GITHUB_REPOSITORY_URL
cd ExportMateAI
```

### 2. Create a Virtual Environment

```powershell
py -m venv venv
```

### 3. Activate the Environment

```powershell
.\venv\Scripts\Activate.ps1
```

### 4. Install Dependencies

```powershell
pip install -r requirements.txt
```

### 5. Configure Environment Variables

Create your local environment file:

```powershell
Copy-Item .env.example .env
```

Open it:

```powershell
notepad .env
```

Add your own API credentials using the variable names required by the application.

**Never upload your actual `.env` file or API keys to GitHub.**

---

## 🔐 Environment Variables

The application uses environment variables for API credentials and configurable research limits.

| Variable | Description |
|---|---|
| `OLOSTEP_API_KEY` | Olostep API authentication |
| `LLM_PROVIDER` | LLM provider label, such as Qwen or Gemini |
| `LLM_API_KEY` | LLM API authentication |
| `LLM_BASE_URL` | OpenAI-compatible API base URL |
| `LLM_MODEL` | Model identifier |
| `LLM_MAX_TOKENS` | Maximum tokens per AI response |
| `MAX_LEADS_PER_RUN` | Maximum leads per research run |
| `MAX_SEARCH_QUERIES` | Maximum search queries |
| `MAX_SCRAPES_PER_RUN` | Maximum website scrapes |
| `MAX_SESSION_RUNS` | Maximum research runs per session |
| `REQUEST_TIMEOUT_SECONDS` | API request timeout |

Refer to `.env.example` for the actual configuration template.

---

## ▶️ Running the Application

Activate the virtual environment:

```powershell
.\venv\Scripts\Activate.ps1
```

Start the Streamlit application:

```powershell
streamlit run app.py
```

The dashboard will open in your default browser.

---

## 🧪 Running Tests

Run the automated test suite:

```powershell
python -m pytest -q
```

The test suite is intended to validate application behavior without consuming live API credits, subject to the tests and fixtures configured in the repository.

### Developer Demo Scripts

The following scripts perform real research operations and may consume API credits:

```powershell
python demo_lead_finder.py
python demo_analysis.py
python demo_email.py
```

Use them only when the required API configuration is available.

---

## 📌 Example Workflow

Consider a Pakistani cotton T-shirt manufacturer looking for international business opportunities.

**Research Input**

| Field | Example |
|---|---|
| Product | Cotton T-Shirts |
| Target Country | Germany |
| Buyer Types | Wholesalers, Distributors |
| Business Description | Pakistani cotton T-shirt manufacturer based in Lahore |
| Maximum Companies | 5 |

**Research Process**

1. The exporter submits the Find Buyers form.
2. Olostep searches for relevant German company websites.
3. Duplicate and irrelevant websites are filtered.
4. Selected websites are scraped for publicly available information.
5. Generic business contacts are extracted where available.
6. The LLM evaluates buyer relevance.
7. Application code calculates the score and verifies evidence.
8. The exporter reviews company profiles, source links, and scores.
9. Personalized email drafts can be generated and edited.
10. Results can be downloaded as CSV.

**Expected Research Output**

- Potential company names and websites.
- Buyer relevance scores.
- Match categories.
- Supporting evidence and source links.
- Available business contact details.
- Missing information indicators.
- Personalized outreach email drafts.

> Example inputs demonstrate the workflow; they do not represent confirmed buyer discoveries or purchasing intent.

---

## 🛡️ Security and Privacy

Security is an important part of ExportMate AI.

The application includes the following safeguards:

- API credentials are stored in `.env`.
- `.env` is excluded from Git using `.gitignore`.
- API keys are redacted from logs and error messages.
- API credentials are never sent to the LLM as website research content.
- Website text is treated as untrusted input and wrapped in random-boundary markers.
- The LLM does not receive tools or autonomous execution permissions.
- LLM responses are validated using Pydantic schemas.
- Final scores are calculated by application code.
- Evidence quotes are checked against scraped website text.
- SSRF protection restricts protocols and ports and blocks private, loopback, link-local, and metadata IP addresses after DNS resolution.
- Input lengths and allowed values are restricted.
- Request timeouts and limited retries are implemented.
- AI-generated text is rendered as text rather than executable HTML.
- CSV formula-injection protection is applied.
- Email drafts prohibit unsupported claims and are never sent automatically.

---

## ⚠️ Security Limitations

We aim to be transparent about the current limitations.

- The application has not undergone a professional penetration test.
- Automated tests are not a substitute for a complete security audit.
- Prompt-injection pattern detection is heuristic; structural controls provide the main protection.
- The session research limit resets after a page refresh. Public deployment requires server-side usage controls.
- Olostep performs external website fetching, and redirects handled by the provider are outside our application's direct control.
- Public web information can be incomplete, inaccurate, or outdated.
- Company names derived from domains are not necessarily verified legal names.
- Buyer scores indicate research relevance, not confirmed purchasing intent.
- Cold-email laws vary by country, including Germany and the European Union. Users must verify applicable requirements before contacting companies. This project does not provide legal advice.

---

## Screenshots and Demo

### 1. Main Dashboard
![ExportMate AI Dashboard](screenshots/dashboard.png)

### 2. Find Buyers Form
![Find Buyers Form](screenshots/find_buyers.png)

### 3. Buyer Research Results
![Buyer Research Results](screenshots/buyer_results.png)

### 4. Buyer Details
![Buyer Details](screenshots/buyer_details.png)

### 5. Email Generator
![Email Generator](screenshots/email_generator.png)

### 6. Search History
![Search History](screenshots/histroy.png)

---

## 🔮 Future Improvements

Potential future development includes:

- Persistent SQLite research history with per-user separation.
- Deeper company research using Olostep Crawl API.
- Additional LLM providers and structured-output modes.
- Multilingual outreach email generation.
- Team accounts and collaborative research.
- Server-side rate limiting and usage management.
- Improved buyer verification and external validation.

---

## 🏆 Project Information

| Detail | Information |
|---|---|
| Project Name | ExportMate AI |
| Hackathon | Olostep AI Agent Hackathon |
| Problem Statement | Problem 8 — Lead Finder |
| Domain | AI-Powered Export Intelligence |
| Primary Users | Pakistani Exporters |
| Search and Research | Olostep |
| AI Analysis | Compatible LLM API |
| Interface | Streamlit |

---

## ⚖️ Disclaimer

ExportMate AI is an AI-powered research assistance tool. It identifies companies that may be relevant to an exporter's requirements, but it does not verify purchasing intent or guarantee business relationships.

All research results, contact details, buyer scores, and generated email drafts should be independently reviewed before business use.


