# Frontend

The frontend has three tabs at the top - Chat, "Documents" for uploading, and "Extracted Data" for browsing the data pulled out of documents.

---

## Prerequisites

Before running the frontend, ensure you have the following installed:

* [Node.js](https://nodejs.org/en/) (v20 or higher is recommended)
* npm (comes installed with Node.js)

## Run the frontend

1. Install Dependencies:

Navigate to the `frontend` folder and run the following command

```bash
npm install
```

2. Start the frontend server

```bash
npm run dev
```

3. Open the browser and navigate to `http://localhost:5173`.

The backend does need to be running, on port 8000. Without it the page loads but every panel shows an error.

Additional commands:

Compiles the TypeScript code and builds the app for production.

```bash
npm run build
```

Builds the finished version into `dist/`. This also type-checks everything, so it is a good way to confirm nothing is broken.

Runs the oxlint linter to catch code errors.

```bash
npm run lint
```

Note about **Package Manager:** The instructions above default to `npm`. If you built this project using `yarn`, `pnpm`, or `bun`, just swap the `npm install` and `npm run dev` commands accordingly.

---

## Three tabs of the frontend page

**Chat** (`src/routes/Chat.tsx`)

Ask a question, watch the answer appear word by word. Every figure has a small
numbered chip after it; clicking one slides open a panel showing the exact sentence
from the report and its page number.

There is a filter bar at the top for limiting a question to a particular company or
report year.

**Documents** (`src/routes/Documents.tsx`)

Drag a PDF in to upload it, and watch its progress. Upload the same file twice and
the page tells you it was already processed, which is worth trying once — it shows
the app is not quietly making duplicates.

**Extracted Data** (`src/routes/Extractions.tsx`)

Employee numbers and sustainability targets the app found on its own, one card per
report. Filter by year and the company list narrows to the companies that actually
have a report for that year.

---

## How the files are organised

```
src/
  main.tsx            Starts the app and sets up the three URLs
  App.tsx             The frame around every page: the tab bar

  routes/
    Chat.tsx          The chat page
    Documents.tsx     Upload and progress
    Extractions.tsx   The extracted data tables

  component/
    Markdown.tsx      Renders the answer, and turns [^c1] markers into
                      clickable citation chips
    SourceDrawer.tsx  The panel that slides out showing a source quote

  libs/
    api.ts            Every call to the backend, in one place
    sse.ts            Reads the streaming answer as it arrives
    types.ts          The shape of the data the backend sends
```

---
