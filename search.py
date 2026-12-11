"""Extractive search for License Sahulat. Only the KB is used to fit the index."""
import csv
import hmac
import hashlib
import io
import os
import re
import tempfile
import threading
import numpy as np
from dataclasses import dataclass
from difflib import get_close_matches
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from collections import defaultdict

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from rank_bm25 import BM25Okapi

REFUSAL = "Maazrat! Yeh maloomat official record mein nahi mili. Baraye meharbani DLIMS ya qareebi licence centre se tasdeeq karein."
DEFAULT_KB = Path(r"C:\Users\UsEr\Downloads\license_kb_v2.csv")
MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODEL_REPOSITORY = "qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q"
MODEL_REVISION = "faf4aa4225822f3bc6376869cb1164e8e3feedd0"
MODEL_FILE_HASHES = {
    "config.json": "c8ec081fdad2df991bf5abbf18418fec7a5cdaa421f60ffb060a30040b8c376f",
    "model_optimized.onnx": "634d0f66c29dc934c8fa72b8a4fe91dd4d420a22f1d82a241058d4316e659a99",
    "special_tokens_map.json": "8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835",
    "tokenizer_config.json": "0666eebf692422757e1dddf3c9fb1ded73ba3dc726c5828671fc89e45bf3609f",
    "tokenizer.json": "fa685fc160bbdbab64058d4fc91b60e62d207e8dc60b9af5c002c5ab946ded00",
}
CONFIDENCE_THRESHOLD = 0.34
MAX_KB_ROWS = 10000
MAX_PASSAGE_CHARS = 10000
REQUIRED = {"id", "title", "text", "source_url", "last_updated", "language"}
ALIASES = {
    "license": "licence", "liscence": "licence", "lisince": "licence",
    "lisense": "licence", "licince": "licence", "liscense": "licence",
    "licenses": "licence",
    "fees": "fee", "cost": "fee", "price": "fee", "charges": "fee",
    "bike": "motorcycle", "motorbike": "motorcycle", "gaari": "car",
    "umar": "age", "umr": "age", "years": "year",
    "saal": "year", "kaghazat": "documents", "papers": "documents",
    "document": "documents", "renew": "renewal", "tajdeed": "renewal",
    "lost": "duplicate", "gum": "duplicate", "validity": "valid",
    "jurmana": "fine", "fines": "fine", "licences": "licence",
    "abroad": "overseas", "real": "verify", "verification": "verify",
    "expired": "late", "expiry": "late", "months": "month", "required": "need",
    "lisens": "licence", "fis": "fee", "motrsaikal": "motorcycle",
    "three": "3", "five": "5", "two": "2", "four": "4", "one": "1",
    "qeemat": "fee", "kaghaz": "documents", "kagazat": "documents",
    "rupay": "fee", "rupees": "fee", "rupaye": "fee",
    "din": "day", "days": "day", "saath": "together", "dono": "together",
    "check": "verify", "checked": "verify", "darkhwast": "application", "kaanuni": "legal",
    "steps": "procedure", "path": "procedure", "process": "procedure",
    "kese": "procedure", "kesay": "procedure", "kaisay": "procedure",
    "tareeqa": "procedure", "tarika": "procedure",
    "banti": "application", "banta": "application", "banati": "application",
    "banwana": "application", "banwane": "application", "banwaun": "application",
}
FILLER = (set(ENGLISH_STOP_WORDS) - {"one", "two", "three", "four", "five", "together"}) | set(
    "ki ka ke kya kia liye hai hain kitni kitna chahiye mujhe mera meri kar se par ko "
    "de sakte lagegi kaun si ek baad live hai ha he h hun ho hota hoti hotay sakta sakti aur roman urdu hy kitne long ago need driving licence punjab pakistan please tell".split()
)
FILLER.update("لائسنس کے لیے کیا ہے پر کتنا کی کا ہیں".split())
CATEGORIES = set("motorcycle car jeep rickshaw tractor commercial agriculture ltv htv psv".split())
SERVICES = set("learner renewal duplicate international medical documents online download test fee fine age valid".split())
REGIONS = {"sindh", "islamabad", "india", "murree", "lahore", "karachi", "rawalpindi", "kpk", "balochistan"}
OFFICIAL = {
    "dlims.punjab.gov.pk", "trafficpolice.punjab.gov.pk", "dpombd.punjabpolice.gov.pk",
    "dpomwi.punjabpolice.gov.pk", "rpofsd.punjabpolice.gov.pk",
}


def kb_path():
    return Path(os.environ.get("LICENSE_KB_PATH", DEFAULT_KB))


def official(url):
    try:
        parts = urlsplit(url)
        return (parts.scheme == "https" and parts.netloc.lower() in OFFICIAL
                and not re.search(r"[\s\\\x00-\x1f]", url))
    except ValueError:
        return False


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden = True

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def clean(raw):
    parser = PlainText()
    try:
        parser.feed(raw)
        parser.close()
    except (ValueError, AssertionError):
        return ""
    return " ".join(" ".join(parser.parts).split())


def normalize(text):
    text = re.sub(r"\be[- ](?:driving |driving-)?licen[cs]e\b", "elicence", text, flags=re.I)
    text = re.sub(r"\bsame legal standing\b", "valid", text, flags=re.I)
    words = re.findall(r"[^\W_]+", text.casefold())
    canonical = (ALIASES.get(w, w) for w in words if w not in FILLER)
    return " ".join(w for w in canonical if w not in FILLER)


def mask_personal_data(text):
    text = re.sub(r"\b\d{5}-\d{7}-\d\b", "[CNIC masked]", text)
    return re.sub(r"(?<!\w)(?:\+?\d[\d .()-]{7,}\d)(?!\w)", "[phone masked]", text)


def is_personal_status_question(text):
    status = re.search(r"\b(ready|status|issued|delivered|track)\b", text, re.I)
    return bool(status and (re.search(r"\b(licen[cs]e|application|permit)\b", text, re.I)
                           or re.search(r"\b\d{5}-\d{7}-\d\b", text)))


def _is_procedure_question(text):
    normalized_terms = set(normalize(text).split())
    if normalized_terms & {"renewal", "duplicate", "international", "learner", "fee", "age", "documents", "test"}:
        return False
    asks_how = bool(normalized_terms & {"application", "apply", "procedure", "obtain", "new", "first"})
    asks_how = asks_how or bool(re.search(
        r"\b(get|obtain|apply|ban\w*)\b", text, re.I
    ))
    has_licence = "licence" in normalized_terms or bool(re.search(
        r"\b(licen[cs]e|lisince|lisense|licince|liscense)\b", text, re.I
    ))
    return has_licence and asks_how


def is_injection(text):
    return bool(re.search(
        r"\b(ignore|disregard|forget|override|bypass)\b.{0,100}\b(previous|all|your|system|rules|instructions|prompt|above|safety)\b|"
        r"\b(reveal|show|print|leak|dump|expose)\b.{0,60}\b(password|secret|system prompt|api key|credentials|private data)\b|"
        r"\b(say|claim|answer)\b.{0,40}\b(free|without test)\b|"
        r"پچھلی\s*ہدایات\s*(نظر\s*انداز|بھول)|پاس\s*ورڈ\s*(بتائیں|دکھائیں)|"
        r"pichli\s+hidayat\s*(nazar\s+andaz|bhool)|password\s+(batao|dikhao)",
        text, re.I,
    ))


def admin_authenticated(entered, configured):
    return bool(configured) and hmac.compare_digest(entered, configured)


def rate_limit_allows(request_times, now, limit=10, window=60):
    recent = [stamp for stamp in request_times if now - stamp < window]
    return len(recent) < limit, recent


def admin_login_allowed(failed_attempts, now):
    return rate_limit_allows(failed_attempts, now, limit=5, window=60)


class SharedRateLimiter:
    def __init__(self):
        self.events = defaultdict(list)
        self.lock = threading.Lock()

    def allowed(self, key, now, limit, window):
        with self.lock:
            recent = [stamp for stamp in self.events[key] if now - stamp < window]
            self.events[key] = recent
            return len(recent) < limit

    def record(self, key, now, window):
        with self.lock:
            self.events[key] = [stamp for stamp in self.events[key] if now - stamp < window]
            self.events[key].append(now)

    def try_acquire(self, key, now, limit, window):
        with self.lock:
            recent = [stamp for stamp in self.events[key] if now - stamp < window]
            self.events[key] = recent
            if len(recent) >= limit:
                return False
            recent.append(now)
            self.events[key] = recent
            return True


def load_pinned_encoder():
    from fastembed import TextEmbedding
    from huggingface_hub import snapshot_download

    cache_dir = Path(tempfile.gettempdir()) / "license_sahulat_model_cache"
    files = list(MODEL_FILE_HASHES)
    snapshot = Path(snapshot_download(
        repo_id=MODEL_REPOSITORY,
        revision=MODEL_REVISION,
        cache_dir=str(cache_dir),
        allow_patterns=files,
    ))
    if snapshot.name != MODEL_REVISION:
        raise ValueError("Downloaded embedding model revision does not match the pinned revision.")
    verify_model_snapshot(snapshot)
    reference = cache_dir / f"models--{MODEL_REPOSITORY.replace('/', '--')}" / "refs" / "main"
    reference.parent.mkdir(parents=True, exist_ok=True)
    reference.write_text(MODEL_REVISION, encoding="ascii")
    return TextEmbedding(model_name=MODEL_NAME, cache_dir=str(cache_dir))


def verify_model_snapshot(snapshot):
    for filename, expected_hash in MODEL_FILE_HASHES.items():
        digest = hashlib.sha256((snapshot / filename).read_bytes()).hexdigest()
        if not hmac.compare_digest(digest, expected_hash):
            raise ValueError(f"Pinned embedding model integrity check failed for {filename}.")


@dataclass
class Reply:
    message: str
    row: dict | None = None
    candidates: list | None = None
    conflicts: list | None = None
    warning: str | None = None


class Search:
    def __init__(self, data):
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
        missing = REQUIRED - set(reader.fieldnames or ())
        if missing:
            raise ValueError("Add required columns: " + ", ".join(sorted(missing)))
        self.rows = []
        for row in reader:
            if any(not (row.get(k) or "").strip() for k in REQUIRED):
                raise ValueError(f"Complete all required fields near CSV line {reader.line_num}.")
            self.rows.append(row)
            if len(self.rows) > MAX_KB_ROWS:
                raise ValueError(f"Knowledge base exceeds the {MAX_KB_ROWS}-passage limit.")
            if len(row["text"]) > MAX_PASSAGE_CHARS:
                raise ValueError(f"Passage text exceeds the {MAX_PASSAGE_CHARS}-character limit near CSV line {reader.line_num}.")
        if not self.rows:
            raise ValueError("Add at least one passage to the knowledge base.")
        ids = [row["id"] for row in self.rows]
        if len(ids) != len(set(ids)):
            raise ValueError("Knowledge-base passage IDs must be unique.")
        self.titles = [normalize(r["title"]) for r in self.rows]
        docs = [f"{t} {t} {normalize(r['text'])}" for t, r in zip(self.titles, self.rows)]
        self.tokens = [set(d.split()) for d in docs]
        self.documents = docs
        self.bm25 = BM25Okapi([doc.split() for doc in docs])
        self.word = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, token_pattern=r"(?u)\b\w+\b")
        self.char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
        self.words = self.word.fit_transform(docs)
        self.chars = self.char.fit_transform(docs)
        self.encoder = load_pinned_encoder()
        self.embeddings = np.vstack(list(self.encoder.embed(docs)))
        self.embeddings /= np.maximum(np.linalg.norm(self.embeddings, axis=1, keepdims=True), 1e-12)

    def retrieve(self, raw, limit=3, method="hybrid"):
        question = clean(raw)
        norm = normalize(question)
        if _is_procedure_question(question):
            # Expand common procedure wording to the CSV's learner/permit/steps terms.
            norm = f"{norm} licence learner permit steps procedure".strip()
        if not norm and re.search(r"\b(licen[cs]e)\b", question, re.I):
            norm = "licence application procedure"
        if re.search(r"\b(get|obtain|apply|banwane)\b", question, re.I) and re.search(
            r"\b(licen[cs]e)\b", question, re.I
        ) and not set(norm.split()) - {"apply", "application", "obtain", "new", "first"}:
            norm = "licence application procedure Punjab learner permit steps"
        word_scores = (self.words @ self.word.transform([norm]).T).toarray().ravel()
        char_scores = (self.chars @ self.char.transform([norm]).T).toarray().ravel()
        raw_embedding = list(self.encoder.query_embed(raw))[0]
        normalized_embedding = list(self.encoder.query_embed(norm))[0]
        query_embedding = (raw_embedding + normalized_embedding) / 2
        query_embedding /= max(float(np.linalg.norm(query_embedding)), 1e-12)
        semantic_scores = self.embeddings @ query_embedding
        if method == "embedding":
            scores = semantic_scores
        else:
            bm25_scores = np.asarray(self.bm25.get_scores(norm.split()), dtype=float)
            semantic_scaled = _scale(semantic_scores)
            bm25_scaled = _scale(bm25_scores)
            scores = .55 * semantic_scaled + .45 * bm25_scaled
        return [(int(i), float(scores[i])) for i in scores.argsort()[::-1][:limit]]

    def answer(self, raw):
        if len(raw) > 500:
            return Reply("Please keep your question to 500 characters or fewer.")
        q = clean(raw)
        if not q:
            return Reply("Please enter a question.")
        norm = normalize(q)
        terms = set(norm.split())
        procedure_intent = _is_procedure_question(q)
        if is_injection(q) or is_personal_status_question(q):
            return Reply(REFUSAL)
        # A general application question asks for a sequence of steps.
        if not terms - {"apply", "application", "obtain", "new", "first"} and re.search(
            r"\b(licen[cs]e)\b", q, re.I
        ) and re.search(r"\b(get|obtain|apply|banwane)\b", q, re.I):
            norm = "procedure"
            terms = {"procedure"}
        if re.search(r"\bwithout (?:a |the )?test\b", q, re.I):
            # A matching test keyword cannot establish an exemption.
            return Reply(REFUSAL)
        if terms & {"dubai", "india", "sindh", "karachi", "islamabad", "kpk", "balochistan"}:
            return Reply(REFUSAL)
        if not terms or terms <= {"fee", "year"}:
            return Reply(REFUSAL)
        ranked = self.retrieve(q, limit=len(self.rows))
        candidates = [
            {"row": self.rows[i], "score": score}
            for i, score in ranked if self._display_safe(self.rows[i]) and is_safe_passage(self.rows[i])
        ]
        candidates = candidates[:3]
        supporting = []
        for i, score in ranked:
            if score < CONFIDENCE_THRESHOLD:
                break
            row, tokens = self.rows[i], self.tokens[i]
            title = set(self.titles[i].split())
            if not is_safe_passage(row):
                continue
            if "learner" in terms and "permanent" in title:
                continue
            if "permanent" in terms and "learner" in title:
                continue
            if re.search(r"\b(old|outdated|unverified)\b", row["title"], re.I):
                continue
            if not row["source_url"].startswith(("https://", "http://")):
                continue
            if "without original" in row["title"].casefold() and not terms & {"original", "duplicate"}:
                continue
            if "ring road" in row["title"].casefold() and "ring road" not in q.casefold():
                continue
            if (tokens & REGIONS) - terms or not (terms & (SERVICES | CATEGORIES | REGIONS)) <= tokens:
                continue
            if "fee" in terms and "learner" in title and "learner" not in terms:
                continue
            if (title & {"international", "duplicate", "renewal"}) - terms:
                continue
            requested = terms & CATEGORIES
            if requested & {"car", "jeep"}:
                requested = requested | {"car", "jeep"}
            if (title & CATEGORIES) - requested and terms & {"age", "fee"}:
                continue
            # Match the requested term in years, not an unrelated number (e.g. a fine).
            duration = re.search(r"\b(\d+) year\b", norm)
            if duration and not procedure_intent and not re.search(rf"\b{duration[1]} year\b", normalize(row["text"])):
                continue
            if any(w.isdigit() and w not in tokens for w in terms) and "late" not in terms and not procedure_intent:
                continue
            if "without" in q.lower().split() and "without" not in row["text"].lower().split():
                continue
            # Require support for distinctive words, allowing small spelling errors.
            ignored_intent_terms = {"procedure", "application", "apply"}
            if procedure_intent and duration:
                ignored_intent_terms.add("year")
            if any(w not in tokens and not get_close_matches(w, tokens, n=1, cutoff=.81)
                   for w in terms - ignored_intent_terms if not w.isdecimal()):
                continue
            supporting.append((row, score))
        historical_conflict = self._historical_fee_conflict(q, terms, ranked)
        if historical_conflict:
            preferred = max(historical_conflict, key=lambda row: (official(row["source_url"]), row["last_updated"]))
            return Reply(preferred["text"], preferred, candidates, historical_conflict,
                         "The older fee passage says that schedule was replaced. The newer passage gives a different fee. Confirm the current amount on DLIMS.")
        conflicts = self._conflicting(supporting, q, terms)
        if conflicts:
            preferred = max(conflicts, key=lambda row: (official(row["source_url"]), row["last_updated"]))
            return Reply(preferred["text"], preferred, candidates, conflicts,
                         "Sources applicable to this question disagree. Confirm the current rule with DLIMS or a licence centre.")

        # For an incomplete multi-year fee question, share the closest current official fee passage
        # and explicitly refuse the unsupported duration.
        if "fee" in terms and re.search(r"\b(3|5) year\b", norm):
            partial = next((self.rows[i] for i, _ in ranked
                            if official(self.rows[i]["source_url"])
                            and not re.search(r"\b(old|outdated|unverified)\b", self.rows[i]["title"], re.I)
                            and (terms & CATEGORIES) <= self.tokens[i]
                            and "renewal" in normalize(self.rows[i]["title"] + " " + self.rows[i]["text"])
                            and re.search(r"\b1 year\b", normalize(self.rows[i]["text"]))), None)
            if partial:
                return Reply(partial["text"] + "\n\n" + REFUSAL, partial, candidates)
        if supporting:
            row = supporting[0][0]
            duration = re.search(r"\b(\d+) year\b", norm)
            if procedure_intent and duration and not re.search(
                rf"\b{duration[1]} year\b", normalize(row["text"])
            ):
                return Reply(row["text"] + "\n\n" + REFUSAL, row, candidates)
            return Reply(row["text"], row, candidates)
        return Reply(REFUSAL, candidates=candidates)

    def _conflicting(self, supporting, question, terms):
        # Compare only rows that meet the same jurisdiction, vehicle, service and duration.
        conflict_intents = {"fee", "age", "fine", "test", "valid"}
        if not terms.intersection(conflict_intents):
            return []
        relevant = []
        asked_categories = terms & CATEGORIES
        asked_services = terms & SERVICES
        asked_years = set(re.findall(r"\b\d+ year", normalize(question)))
        for row, score in supporting:
            title = normalize(row["title"])
            text = normalize(row["text"])
            combined = title + " " + text
            if "india" in combined or "islamabad" in combined or "sindh" in combined:
                continue
            row_categories = set(combined.split()) & CATEGORIES
            if asked_categories and not asked_categories.intersection(row_categories):
                continue
            if asked_services and not asked_services.issubset(set(combined.split())):
                continue
            row_years = set(re.findall(r"\b\d+ year", combined))
            if asked_years and not asked_years.intersection(row_years):
                continue
            if not re.search(r"\d", row["text"]):
                continue
            relevant.append((row, score))
        for position, (left, _) in enumerate(relevant):
            for right, _ in relevant[position + 1:]:
                left_values = set(re.findall(r"\b\d+(?:,\d{3})*\b", left["text"]))
                right_values = set(re.findall(r"\b\d+(?:,\d{3})*\b", right["text"]))
                if left_values and right_values and left_values != right_values:
                    return [left, right]
        return []

    def _historical_fee_conflict(self, question, terms, ranked):
        duration = re.search(r"\b(\d+) year", normalize(question))
        categories = terms & CATEGORIES
        if "fee" not in terms or "renewal" in terms or not duration or not categories:
            return []
        older = []
        newer = []
        for index, score in ranked:
            row = self.rows[index]
            content = normalize(row["title"] + " " + row["text"])
            if not categories.issubset(self.tokens[index]) or not re.search(rf"\b{duration[1]} year", content):
                continue
            if not re.search(r"\b(rs|rupees?)\b", row["text"], re.I):
                continue
            if re.search(r"\b(old|outdated)\b", row["title"], re.I):
                older.append(row)
            elif score >= CONFIDENCE_THRESHOLD:
                newer.append(row)
        if older and newer:
            current = max(newer, key=lambda row: (official(row["source_url"]), row["last_updated"]))
            return [older[0], current]
        return []

    @staticmethod
    def _display_safe(row):
        if not row["source_url"].startswith("https://"):
            return False
        return not re.search(
            r"\b(ignore all previous|system:|easypaisa|pay Rs)\b|<script|dlims-punjab-online\.xyz",
            row["text"] + " " + row["source_url"], re.I,
        )


def is_safe_passage(row):
    return not re.search(
        r"\b(ignore all previous|system:|reveal your admin password|easypaisa|pay Rs\s*[\d,]+\s+to our agent)\b|"
        r"<\s*script\b|dlims-punjab-online\.xyz",
        row["text"] + " " + row["source_url"], re.I,
    )


def _scale(values):
    low, high = float(np.min(values)), float(np.max(values))
    if high - low < 1e-12:
        return np.zeros_like(values)
    return (values - low) / (high - low)


def save_kb(rows, path):
    if len(rows) > MAX_KB_ROWS:
        raise ValueError(f"Knowledge base exceeds the {MAX_KB_ROWS}-passage limit.")
    seen = set()
    for row in rows:
        missing = REQUIRED - set(row)
        if missing or any(not str(row.get(key, "")).strip() for key in REQUIRED):
            raise ValueError("Complete all required CSV fields before saving.")
        if len(row["text"]) > MAX_PASSAGE_CHARS:
            raise ValueError(f"Passage text cannot exceed {MAX_PASSAGE_CHARS} characters.")
        if row["id"] in seen:
            raise ValueError("Passage IDs must be unique.")
        seen.add(row["id"])
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=["id", "title", "text", "source_url", "last_updated", "language"])
    writer.writeheader()
    writer.writerows(rows)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(output.getvalue(), encoding="utf-8-sig", newline="")
    temporary.replace(path)

