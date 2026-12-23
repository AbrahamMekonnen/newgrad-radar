# HireRadar

One place for the whole new-grad job search: find roles, prepare, apply and keep track.

Entry-level software jobs are spread across hundreds of career pages, and every application asks for the same details again. HireRadar collects the openings and uses AI to handle the repetitive part of applying.

## What it does

- **Finds jobs.** Scheduled scrapers read Greenhouse, Lever, Ashby and Workday boards, plus sources such as SimplifyJobs, Hacker News, USAJobs and Adzuna. The company directory covers 1,700+ job boards.
- **Applies for you, when you say so.** An agent prepares the application from your profile, and a browser extension fills in the real form.
- **Tailors your resume** to a job description.
- **Prepares you for interviews**, with questions collected by company.
- **Finds recruiters** at the companies you follow.
- **Alerts you** to new matches by push notification or email.
- **Tracks everything**, with an application board and analytics.

## How auto-apply works

```mermaid
flowchart LR
    U[You choose a job<br/>or set a rule] --> Q[(Queue)]
    Q --> P[Prepare answers]
    P --> E[Browser extension<br/>fills the live form]
    E --> C{Confirmed by the<br/>company's site?}
    C -- yes --> S[Submitted]
    C -- needs you --> W[Waiting for you]
```

- **Facts come from your profile.** Work authorization, education and similar answers are looked up, not generated.
- **AI writes the open-ended answers**, such as "Why this company?", from your resume and in your own style.
- **You stay in control.** It works only on jobs you picked, or that match a rule you set. The extension does not solve CAPTCHAs. When a form needs one, or a fact it does not have, it stops and asks you.
- **Submitted means submitted.** An application counts only after the company's site confirms it.

This part is in active development. Support differs per application system; Greenhouse, Lever and Ashby are the furthest along.

## Built with

| | |
|---|---|
| Web app | Next.js, React, TypeScript, Tailwind CSS |
| Data and sign-in | Supabase (PostgreSQL, Auth, row-level security) |
| Scrapers and workers | Python, on scheduled GitHub Actions |
| AI | Gemini, with Groq and other providers as fallbacks |
| Browser extension | Chrome Manifest V3 |

## Run it locally

You need Node 20.9+, Python 3.10+ and a free [Supabase](https://supabase.com) project.

```bash
git clone https://github.com/AbrahamMekonnen/newgrad-radar.git
cd newgrad-radar
npm install
cp .env.example .env.local    # add your Supabase keys and a Gemini key

npx supabase login
npx supabase link --project-ref <your-project-ref>
npx supabase db push          # create the tables

npm run dev                   # http://localhost:3000
```

To collect jobs:

```bash
cd scraper
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python cli.py list            # available sources
python cli.py run-all
```

The [setup guide](docs/SETUP.md) covers every option. To load the browser extension, see [extension/README.md](extension/README.md).

## Project layout

```
src/          web app and API routes
scraper/      job sources, alerts, recruiter search, application preparation
extension/    browser extension that fills in applications
supabase/     database migrations
docs/         architecture and design notes
```

More detail: [architecture](docs/ARCHITECTURE.md), [database](docs/DATABASE.md), [auto-apply](docs/AUTO_APPLY.md), [scrapers](docs/SCRAPER.md).

## Tests

```bash
npm test
```
