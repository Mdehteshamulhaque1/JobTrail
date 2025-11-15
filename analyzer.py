# analyzer.py - TF-IDF based matching with optional SBERT fallback
import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
try:
    from sentence_transformers import SentenceTransformer, util
    SBERT_MODEL = SentenceTransformer('all-MiniLM-L6-v2')
    USE_SBERT = True
except Exception:
    SBERT_MODEL = None
    USE_SBERT = False

# small stopword list fallback to avoid NLTK dependency heavy calls
STOP = set([
    'the','and','is','in','to','with','a','an','for','of','on','by','be','this','that','are','as','it','or','from','at','we','you','your'
])

def clean_text(text):
    if not text: return ''
    text = text.lower()
    text = re.sub(r'[\W_]+', ' ', text)
    words = [w for w in text.split() if w not in STOP and len(w)>1]
    return ' '.join(words)

def tfidf_similarity(a, b):
    a_c = clean_text(a); b_c = clean_text(b)
    try:
        vec = TfidfVectorizer(ngram_range=(1,2)).fit([a_c, b_c])
        tf = vec.transform([a_c, b_c])
        sim = cosine_similarity(tf[0], tf[1])[0][0]
        return float(sim)
    except Exception:
        return 0.0

def sbert_similarity(a,b):
    emb1 = SBERT_MODEL.encode([a], convert_to_tensor=True)
    emb2 = SBERT_MODEL.encode([b], convert_to_tensor=True)
    sim = util.cos_sim(emb1, emb2).item()
    return float(sim)

def analyze_text_pair(resume_text, jd_text):
    # returns score_pct (0..100), confidence (0..1), matching list, missing list, headline
    if USE_SBERT:
        raw_sim = sbert_similarity(resume_text, jd_text)  # in [-1,1] usually
        score_pct = round(((raw_sim + 1) / 2) * 100, 1)
        confidence = min(1.0, max(0.0, (abs(raw_sim))))
    else:
        raw_sim = tfidf_similarity(resume_text, jd_text)  # 0..1
        score_pct = round(raw_sim * 100, 1)
        confidence = raw_sim

    jd_keywords = get_top_keywords(jd_text, n=30)
    resume_keywords = get_top_keywords(resume_text, n=60)
    matching = [k for k in jd_keywords if k in resume_keywords]
    missing = [k for k in jd_keywords if k not in resume_keywords]

    headline = "Experienced in " + (matching[0] if matching else (resume_keywords[0] if resume_keywords else "Software Development"))
    return score_pct, confidence, matching, missing, headline

def get_top_keywords(text, n=10):
    text = clean_text(text)
    words = text.split()
    freq = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1
    items = sorted(freq.items(), key=lambda x: x[1], reverse=True)
    return [w for w,_ in items[:n]]

def suggest_improvements(resume_text, jd_text, top_n=5):
    jd_keys = get_top_keywords(jd_text, n=30)
    resume_keys = get_top_keywords(resume_text, n=80)
    missing = [k for k in jd_keys if k not in resume_keys]
    suggestions = []
    for k in missing[:top_n]:
        suggestions.append(f"Highlight experience or a short project bullet about '{k}'. Add specific outcomes/metrics where possible.")
    if not suggestions:
        suggestions.append("Good match. Add numeric results in project bullets to increase impact.")
    return suggestions
