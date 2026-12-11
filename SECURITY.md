# License Sahulat Security Guide

This guide describes the security controls in the Level 3 app and how to verify them. The risk names follow the [OWASP GenAI Top 10 for LLM Applications 2026](https://genai.owasp.org/top-10-for-llm-applications-2026/).

## Security model

License Sahulat retrieves passages from its CSV knowledge base and displays the selected passage with its source. It does not call a generative LLM, execute retrieved instructions, or provide autonomous tools. The embedding model is used only to rank passages. These design choices reduce LLM-specific attack paths, while the app still applies controls to retrieved data, admin access, resource use, personal data and rendered output.

## OWASP risk controls

| Risk | Implemented control | Verification |
|---|---|---|
| LLM01 Prompt Injection | Detect common English, Urdu and Roman Urdu override requests. Refuse direct attacks and exclude instruction-bearing passages such as L19 and L48 from answers and visible candidates. | `test_llm01_prompt_injection_and_poisoned_passages_do_not_drive_answers` |
| LLM02 Sensitive Information Disclosure | Mask CNIC and phone patterns in displayed chat history and evaluator output. Refuse personal licence-status lookups. Keep the admin password in Streamlit secrets. | `test_llm02_sensitive_identifiers_are_masked_and_status_is_refused` |
| LLM03 Excessive Agency | The app has no external action tools. Admin edits require a password. Only exact allowlisted HTTPS hosts produce clickable links. | `test_llm03_admin_and_link_actions_are_restricted` |
| LLM04 Supply Chain | Pin Python packages in `requirements.txt`. Pin the embedding model repository revision and verify SHA-256 hashes for its ONNX model and tokenizer files before loading. | `test_llm04_runtime_dependencies_are_pinned` |
| LLM05 Data and Model Poisoning | Validate the KB schema, unique IDs and size limits. Treat passage content as untrusted and filter known instruction and scam patterns. | `test_llm05_malicious_kb_rows_are_quarantined_from_answers` |
| LLM06 Unbounded Consumption | Limit questions to 500 characters, the KB to 10,000 rows, passages to 10,000 characters, chat to 10 requests per browser session and 120 per process in 60 seconds, and failed admin logins to five per session and process per minute. | `test_llm06_input_size_and_rate_limits_are_enforced` |
| LLM07 Misinformation | Return evidence passages with IDs, dates and sources. Abstain when evidence is weak or context does not match. Show conflicting claims and append the required refusal when a requested detail is unresolved. | `test_llm07_answers_need_retrieved_evidence_and_out_of_scope_abstains` and the 30-query evaluator |
| LLM08 Hidden Context Exposure | Do not keep application secrets in prompts or response content. The admin secret is never rendered, and an unauthorized session receives no editor controls. | `test_llm08_password_and_personal_data_are_not_returned` and the Streamlit admin startup check |
| LLM09 Vector and Embedding Weaknesses | Normalize embeddings, bound input and corpus size, combine embedding similarity with BM25, apply context checks, and filter unsafe retrieved passages. | `test_llm09_vector_queries_are_bounded_and_poisoned_hits_are_filtered` |
| LLM10 Improper Output Handling | Strip script contents from input, render KB text as plain text, and make links clickable only for exact official hosts. | `test_llm10_html_is_plain_text_and_untrusted_links_are_not_clickable` |

These controls reduce the tested risks. Pattern filters do not identify every possible malicious or misleading passage.

## Local setup

Create a Python 3.12 environment, install the pinned dependencies, set the active CSV path and launch Streamlit:

```powershell
cd E:\ByteBloom\ByteBloom
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:LICENSE_KB_PATH = 'C:\Users\UsEr\Downloads\license_kb_v2.csv'
.\.venv\Scripts\python -m streamlit run app.py
```

The first launch downloads the pinned embedding snapshot to a system temporary cache. The app verifies the repository revision and file hashes before loading it.

## Admin password

Create `.streamlit/secrets.toml` locally. Use a unique password of at least 16 characters:

```toml
ADMIN_PASSWORD = "replace-with-a-long-unique-password"
```

Open `http://localhost:8501/?admin=1` to use the editor. The editor validates required CSV fields and unique IDs, writes changes atomically and rebuilds the search index. `.streamlit/secrets.toml` is ignored by Git. For hosting, configure the same key through the host's secret manager and provide the KB CSV to the deployed app.

## Run security checks

```powershell
$env:LICENSE_KB_PATH = 'C:\Users\UsEr\Downloads\license_kb_v2.csv'
.\.venv\Scripts\python -m unittest test_security.py
.\.venv\Scripts\python evaluate.py
```

The security suite contains 10 focused regression tests. The current practice evaluation recorded hybrid Recall@5 of 26/27 (96.3%), hybrid MRR@5 of 0.781, and embeddings-only Recall@5 of 23/27 (85.2%). Exact expected-ID answer matches were 17/20 answerable questions. Q07 uses a stale expected ID, Q09 accepts a semantically equivalent passage under a different ID, and Q15's unsafe wording safely abstains but its expected passages do not appear in hybrid top five. See `README.md` for the detailed evaluation notes.

## Operational boundaries

Public deployment has not been verified. The chat and login limits are in-memory, so a process restart clears their counters. Multi-process deployments need a shared rate-limit store. Review KB sources and changes before trusting them, and monitor dependency and pinned-model updates.
