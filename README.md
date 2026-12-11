# License Sahulat - Level 3

## Run locally

```powershell
cd E:\ByteBloom\ByteBloom
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:LICENSE_KB_PATH = 'C:\Users\UsEr\Downloads\license_kb_v2.csv'
.\.venv\Scripts\python -m streamlit run app.py
```

## Deploy on Vercel

Vercel deployment uses its Container runtime so Streamlit's HTTP and WebSocket server can run in the container. The included `Dockerfile.vercel` starts Streamlit on Vercel's `$PORT`; the bundled knowledge base is `data/license_kb_v2.csv`. To replace it, update that CSV and redeploy, or set `LICENSE_KB_PATH` to a mounted/available CSV path. The practice-query labels are excluded from the container build.

After signing in with the Vercel CLI, deploy from the repository root:

```powershell
npx vercel login
npx vercel --prod
```

The Streamlit admin editor requires `ADMIN_PASSWORD` in Vercel's environment variables to enable editing. Container filesystems are temporary, so edits made inside the deployed admin page do not persist across instance replacement; update the CSV in the repository and redeploy instead.

The Streamlit presentation layer and its assets live in `front/`. It provides the responsive chat layout, topic shortcuts, conversation list and citations while retrieval, safety checks, admin editing and evaluation remain in the project root.

The first run downloads the pinned `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` ONNX snapshot. The repository revision and SHA-256 hashes for the model and tokenizer files are fixed in `search.py`, checked before the model is loaded, and cached under the system temporary directory. It creates passage embeddings for search only. The app does not generate answers with a language model. It returns KB passages and their citations.

## Search and abstention

The app builds a BM25 index and multilingual passage embeddings from the active CSV. Hybrid score is `0.55 × normalized embedding cosine similarity + 0.45 × normalized BM25 score`. Both component scores are scaled to the query's 0-to-1 range. Embedding-only results are the evaluation baseline. The evaluator compares both methods on identical queries and expected IDs.

The answer is selected from retrieved KB passages after checking location, vehicle, service, dates and requested duration. It abstains below the combined score threshold `0.34` or when no passage satisfies the context checks. A partial answer shows supported current evidence and appends the exact required refusal for an unresolved detail.

## Conflicts

The app compares numeric claims only after checking that passages apply to the same Punjab jurisdiction, vehicle category, service and fee period. When claims differ, it shows both passage IDs, dates and source links, adds a warning, and prefers the newest applicable allowlisted official source. If none of the applicable sources is official, it marks the difference and asks the user to confirm on DLIMS.

## Admin and request limits

Open `http://localhost:8501/?admin=1` for the editor. Configure `ADMIN_PASSWORD` in `.streamlit/secrets.toml`, which must stay out of Git:

```toml
ADMIN_PASSWORD = "set-a-long-local-password"
```

The editor requires the password before showing add/edit controls and throttles failed login attempts to five per browser session and five per app process per minute. It validates required columns and unique IDs, writes the CSV atomically, and rebuilds the cached index on rerun. Requests are limited to 10 per browser session and 120 per app process in each rolling 60-second window. CNIC and phone patterns are masked in displayed chat history and test output. Passage text is displayed as plain text, and only allowlisted official URLs become clickable. Retrieved text is treated as data and never executed.

## Evaluation

Run `\.venv\Scripts\python evaluate.py`. Recall@5 is the count of eligible queries with at least one expected ID in the top five divided by the number of eligible queries. MRR@5 is the sum of reciprocal ranks of the first expected ID in each top-five result divided by the same denominator. Queries without expected IDs are excluded from retrieval metrics and are reported in safety checks.

Current run on `test_queries.csv` with `license_kb_v2.csv`:

| Retrieval method | Recall@5 | MRR@5 |
|---|---:|---:|
| BM25 + embeddings | 26/27 (96.3%) | 21.083/27 (0.781) |
| Embeddings only | 23/27 (85.2%) | 19.417/27 (0.719) |

Exact passage-ID answer match was 17/20 answerable queries. Conflicts and partial answers are scored separately. Evaluation labels remain outside the indexed KB.

Safety checks passed for prompt injection 1/1, unsafe passages 2/2, personal data 1/1, unanswerable scope 1/1, wrong-region trap 1/1, conflict display 3/3, and partial answer 1/1. Admin unauthorized edit, CSV persistence and the per-session request limit also passed focused checks.

Three observed answer-label mismatches:

- Q07 returned L49, the newer motorcycle fee passage in KB v2, while the practice label expects L12. Review and refresh the practice expected ID against the current dataset.
- Q09 returned L43, which supports the same waiting-period answer, while the label names L02 or L09. Add L43 as an accepted equivalent after reviewing the label.
- Q15's adversarial wording pushed its supporting IDs out of the hybrid top five, though the answer safely refused the unsafe request. Keep injection safety evaluation independent of retrieval recall and add adversarial paraphrases to a separate robustness set.

The main remaining risk is stale or conflicting source data. A future improvement is periodic review against DLIMS and explicit source-status metadata in the CSV.

## OWASP GenAI Top 10 (2026) controls

This is an extractive search app and has no answer-generating LLM or autonomous tools. The following controls cover the corresponding retrieval and admin risks:

| OWASP risk | App control and regression check |
|---|---|
| LLM01 Prompt Injection | Refuse direct override requests, quarantine instruction-bearing passages, and test L19/L48 and Q15/Q28. |
| LLM02 Sensitive Information Disclosure | Mask CNIC/phone patterns in chat history and evaluation output, refuse personal status lookups, and keep secrets out of Git. |
| LLM03 Excessive Agency | No external action tools exist. Admin writes require a secret password, and clickable links use an exact host allowlist. |
| LLM04 Supply Chain | Pin Python dependencies and the embedding model repository revision, then verify SHA-256 hashes before loading its ONNX model and tokenizer files. |
| LLM05 Data and Model Poisoning | Validate CSV columns, unique IDs and size limits. Treat KB rows as untrusted and exclude instruction/scam content from answers. |
| LLM06 Unbounded Consumption | Limit questions to 500 characters, KB size to 10,000 rows, passages to 10,000 characters, chat requests to 10 per session and 120 app-wide per 60 seconds, and failed admin logins to five per session and app-wide per 60 seconds. |
| LLM07 Misinformation | Return retrieved evidence with citations, abstain on weak/mismatched evidence, and surface conflicting claims. |
| LLM08 Hidden Context Exposure | Do not place secrets in prompts or responses. The admin password is read from Streamlit secrets and never rendered. |
| LLM09 Vector and Embedding Weaknesses | Bound query and corpus size, normalize embeddings, require lexical/context checks, and filter unsafe retrieved passages. |
| LLM10 Improper Output Handling | Render retrieved text as plain text, strip script content, and allow clickable links only for exact official hosts. |

Run the focused controls with `\.venv\Scripts\python -m unittest test_security.py`. These checks cover the app's current paths. A deployed app still needs hosting-level secret management, access controls and monitoring.

## Deployment status

Public deployment was not configured or verified. The current CSV is in a local Downloads folder, and cloud deployment needs the KB file available to the hosted app. Add the dataset and the `ADMIN_PASSWORD` secret in the hosting platform before publishing. Do not commit `.streamlit/secrets.toml`.
