# ByteBloom License Sahulat - Basic

Run with Python 3.12 in PowerShell:

```powershell
cd E:\ByteBloom\ByteBloom
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m streamlit run app.py
```

The default knowledge base is `C:\Users\UsEr\Downloads\license_kb_v2.csv`. To use another compatible CSV, set `LICENSE_KB_PATH` in the same PowerShell session before launching:

```powershell
$env:LICENSE_KB_PATH = 'C:\path\to\your\license_kb.csv'
```

The CSV must contain `id,title,text,source_url,last_updated,language`. Search uses word TF-IDF and character TF-IDF over the knowledge base only. Answers quote the selected passage and cite its ID and URL. URLs are clickable only for a short allowlist of official Punjab licence/police hosts.

Run the practice evaluation with `\.venv\Scripts\python evaluate.py`. Practice labels are read only by the evaluator and never added to the search index.
