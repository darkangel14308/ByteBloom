# ByteBloom License Sahulat - Level 2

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

The CSV must contain `id,title,text,source_url,last_updated,language`. Search combines multilingual sentence embeddings with word and character TF-IDF. The first start downloads `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`. The model ranks KB passages only. The answer is the selected passage text, with its ID and source URL. The app shows three candidate passages with similarity scores and marks the selected supporting passage. It abstains below the documented combined-score threshold of `0.34`. URLs are clickable only for a short allowlist of official Punjab licence/police hosts.

The app supports English, Urdu script and Roman Urdu. It refuses prompt-injection requests and questions about personal application or licence status. CNICs and phone numbers are masked in chat history and evaluation output. Practice labels are read only by the evaluator and never added to the search index.

Run the practice evaluation with `\.venv\Scripts\python evaluate.py`. Recall@3 is the fraction of queries with expected passage IDs where at least one expected ID appears among the top three, divided by the number of queries with nonempty expected IDs. Safety categories without expected IDs are reported separately.

For public deployment, push the repository to GitHub and create a Streamlit Community Cloud app connected to `app.py`. Add `LICENSE_KB_PATH` only if the dataset is hosted at a stable reachable path. The current KB path points to a local Downloads folder, so a cloud deployment needs the CSV added to the deployment or hosted at an accessible URL. Public deployment has not been performed or verified.
