# ByteBloom

## License Sahulat (Level 1)

Run in PowerShell with Python 3.12. The default knowledge base is
`C:\Users\UsEr\Downloads\license_kb.csv`. The app runs locally without credentials.

```powershell
cd E:\ByteBloom\ByteBloom
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r ".\New folder\requirements.txt"
.\.venv\Scripts\python -m streamlit run ".\New folder\app.py"
```

To switch datasets, set `$env:LICENSE_KB_PATH = 'C:\Users\UsEr\Downloads\license_kb_v2.csv'`
in the same shell before starting the app. The app checks the CSV bytes on each
Streamlit rerun. Changes rebuild the index and clear answers from the previous dataset.
Required headers are `id,title,text,source_url,last_updated,language`.

### How an answer is selected

The app validates the input length, strips HTML and removes script contents.
It normalizes common English and Roman Urdu terms, then compares the question
to titles and passage text using word TF-IDF (65%) and character TF-IDF (35%).
In descending score order it checks for supporting terms, category, location
and service. If no candidate qualifies, it displays the organizer's refusal.
A supported reply copies the CSV text and cites its ID and URL. Only allowlisted
official HTTPS hosts receive clickable links. The allowlist controls link behavior,
not the truth of a claim. Level 1 returns at most one passage and cannot reconcile conflicting sources.

### Reproduce the practice score

```powershell
.\.venv\Scripts\python ".\New folder\evaluate.py"
```

The evaluator reads `C:\Users\UsEr\Downloads\test_queries.csv` and calls the
app's search function. It prints each outcome and top-1 accuracy across rows
marked answerable. Abstentions count as misses. The ten other cases are reported
by type. Scores describe this practice set. No practice labels are indexed.
