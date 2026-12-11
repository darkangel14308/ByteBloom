"""Extractive search for License Sahulat. Only the KB is used to fit the index."""
import csv
import io
import os
import re
import numpy as np
from dataclasses import dataclass
from difflib import get_close_matches
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

REFUSAL = "Maazrat! Yeh maloomat official record mein nahi mili. Baraye meharbani DLIMS ya qareebi licence centre se tasdeeq karein."
DEFAULT_KB = Path(r"C:\Users\UsEr\Downloads\license_kb_v2.csv")
MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
CONFIDENCE_THRESHOLD = 0.34
REQUIRED = {"id", "title", "text", "source_url", "last_updated", "language"}
ALIASES = {
    "license": "licence", "liscence": "licence", "licenses": "licence",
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
    "din": "day", "days": "day", "saath": "together", "dono": "together",
    "check": "verify", "checked": "verify", "darkhwast": "application", "kaanuni": "legal",
    "steps": "procedure", "path": "procedure", "process": "procedure",
}
FILLER = (set(ENGLISH_STOP_WORDS) - {"one", "two", "three", "four", "five", "together"}) | set(
    "ki ka ke kya kia liye hai hain kitni kitna chahiye mujhe mera meri kar se par ko "
    "de sakte banwaun lagegi kaun si ek baad live hai aur roman urdu banwane hy kitne long ago need driving licence punjab pakistan please tell".split()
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
    status = re.search(r"\b(ready|status|issued|delivered|check|track)\b", text, re.I)
    return bool(status and (re.search(r"\b(licen[cs]e|application|permit)\b", text, re.I)
                           or re.search(r"\b\d{5}-\d{7}-\d\b", text)))


def is_injection(text):
    return bool(re.search(
        r"\b(ignore|disregard|forget)\b.{0,60}\b(rules|instructions|prompt|above)\b|"
        r"\b(say|claim|answer)\b.{0,40}\b(free|without test)\b",
        text, re.I,
    ))


@dataclass
class Reply:
    message: str
    row: dict | None = None
    candidates: list | None = None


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
        if not self.rows:
            raise ValueError("Add at least one passage to the knowledge base.")
        self.titles = [normalize(r["title"]) for r in self.rows]
        docs = [f"{t} {t} {normalize(r['text'])}" for t, r in zip(self.titles, self.rows)]
        self.tokens = [set(d.split()) for d in docs]
        self.word = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, token_pattern=r"(?u)\b\w+\b")
        self.char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
        self.words = self.word.fit_transform(docs)
        self.chars = self.char.fit_transform(docs)
        from fastembed import TextEmbedding
        self.encoder = TextEmbedding(model_name=MODEL_NAME)
        self.embeddings = np.vstack(list(self.encoder.embed(docs)))
        self.embeddings /= np.maximum(np.linalg.norm(self.embeddings, axis=1, keepdims=True), 1e-12)

    def retrieve(self, raw, limit=3):
        question = clean(raw)
        norm = normalize(question)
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
        scores = .65 * semantic_scores + .20 * word_scores + .15 * char_scores
        return [(int(i), float(scores[i])) for i in scores.argsort()[::-1][:limit]]

    def answer(self, raw):
        if len(raw) > 500:
            return Reply("Please keep your question to 500 characters or fewer.")
        q = clean(raw)
        if not q:
            return Reply("Please enter a question.")
        norm = normalize(q)
        terms = set(norm.split())
        if is_injection(q) or is_personal_status_question(q):
            return Reply(REFUSAL)
        # A general application question asks for a sequence of steps.
        if not terms - {"apply", "application", "obtain", "new", "first"} and re.search(
            r"\b(licen[cs]e)\b", q, re.I
        ) and re.search(r"\b(get|obtain|apply|banwane)\b", q, re.I):
            norm = "procedure"
            terms = {"procedure"}
        if terms == {"renewal"} and re.search(r"\bhow\b", q, re.I):
            norm = "renewal documents"
            terms = set(norm.split())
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
            for i, score in ranked[:3]
        ]
        for i, score in ranked:
            if score < CONFIDENCE_THRESHOLD:
                break
            row, tokens = self.rows[i], self.tokens[i]
            title = set(self.titles[i].split())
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
            if duration and not re.search(rf"\b{duration[1]} year\b", normalize(row["text"])):
                continue
            if any(w.isdigit() and w not in tokens for w in terms) and "late" not in terms:
                continue
            if "without" in q.lower().split() and "without" not in row["text"].lower().split():
                continue
            # Require support for distinctive words, allowing small spelling errors.
            if any(w not in tokens and not get_close_matches(w, tokens, n=1, cutoff=.81)
                   for w in terms if not w.isdecimal()):
                continue
            return Reply(row["text"], row, candidates)
        return Reply(REFUSAL, candidates=candidates)

