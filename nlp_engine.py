"""
Synapse NLP Engine — Professional keyword & concept extraction without external libraries.

Pipeline:
  1. Tokenisation + POS tagging (regex-based tagger)
  2. Noun phrase chunking  (NP = (Adj|Noun)* Noun)
  3. Dynamic compound detection (top-scored bigrams & trigrams)
  4. TF-IDF scoring with length & position bias
  5. Co-occurrence relationship mapping
  6. Concept deduplication & normalisation
  7. Section-aware clustering
"""

import re, math, string
from collections import defaultdict, Counter

# ─────────────────────────────────────────────────────────────────────────────
# 1. WORD LISTS
# ─────────────────────────────────────────────────────────────────────────────

STOPWORDS = frozenset({
    # Articles / pronouns / prepositions / conjunctions
    'a','an','the','and','or','but','if','in','on','at','to','for',
    'of','by','as','is','it','its','be','are','was','were','been',
    'have','has','had','do','does','did','will','would','could','should',
    'may','might','must','shall','can','need','dare','ought','used',
    'i','me','my','we','our','you','your','he','him','his','she','her',
    'they','them','their','this','that','these','those','who','whom',
    'which','what','where','when','why','how','both','all','each','every',
    'few','more','most','some','any','no','nor','not','only','own','same',
    'so','than','too','very','also','just','because','since','while',
    'although','though','even','still','yet','then','there','here',
    'up','down','out','off','over','under','into','onto','from','with',
    'about','above','after','before','between','through','during','against',
    # Generic verbs / adjectives that carry no domain meaning
    'use','uses','using','used','make','makes','making','made',
    'get','gets','getting','got','give','gives','giving','given',
    'take','takes','taking','taken','come','comes','coming','came',
    'go','goes','going','went','know','knows','known','think','thought',
    'see','seen','look','looks','want','wants','become','becomes',
    'include','includes','including','involve','involves','involving',
    'allow','allows','ensure','ensures','provide','provides','providing',
    'help','helps','helping','enable','enables','enabling',
    'call','called','calls','refer','refers','referred','consist',
    'require','requires','required','represent','represents','represented',
    # Ultra-generic nouns
    'way','thing','things','part','parts','type','types','kind','kinds',
    'number','numbers','set','sets','group','groups','case','cases',
    'point','points','term','terms','value','values','result','results',
    'step','steps','level','levels','example','examples','form','forms',
    'aspect','aspects','role','roles','item','items','list','lists',
    'note','notes','problem','problems','information','data',
    # Filler adjectives
    'good','great','large','small','high','low','new','old','long','short',
    'simple','complex','different','various','specific','general','common',
    'important','useful','possible','likely','similar','able','available',
    'given','known','certain','main','major','key','basic','specific',
    # Modal / auxiliary
    'often','usually','typically','generally','sometimes','always','never',
    'well','simply','effectively','efficiently','easily','quickly',
    'however','therefore','thus','hence','moreover','furthermore',
    'additionally','consequently','otherwise','indeed','rather',
})

# Words that are verbs — used by POS tagger to block verb-heavy NPs
_VERB_SUFFIXES = ('ise','ize','ify','ate','ect','ain','ure','end','ove',
                  'ing','tion','sion','ment')  # gerunds/nominals handled separately

# ─────────────────────────────────────────────────────────────────────────────
# 2. REGEX-BASED POS TAGGER
# ─────────────────────────────────────────────────────────────────────────────

# Each entry: (compiled_regex, POS_tag)
_POS_RULES = [
    # Nominal compounds / known technical suffixes → NOUN
    (re.compile(r'\b\w+(?:tion|sion|ment|ness|ity|ism|ist|ics|ogy|phy|omy|ery|ary|ory|ence|ance|hood|ship|ware|base|work|flow|line|set|tree|net|node|edge|path|code|type|class|list|sort|heap|hash|queue|stack|graph|map|key|log|file|port|gate|ring|loop|pipe|byte|bit)\b', re.I), 'NOUN'),
    # Adjectival suffixes → ADJ
    (re.compile(r'\b\w+(?:al|ial|ic|ical|ive|ous|ful|less|ary|ory|able|ible|ent|ant|ular|ular)\b', re.I), 'ADJ'),
    # Past participle / passive adjective → ADJ
    (re.compile(r'\b\w+(?:ed)\b', re.I), 'ADJ'),
    # Gerund → can be NOUN in context, tag as NOUN
    (re.compile(r'\b\w+(?:ing)\b', re.I), 'NOUN'),
    # Plural common nouns (fallback)
    (re.compile(r'\b[a-z]{3,}s\b'), 'NOUN'),
    # Title-case words (proper nouns) → NOUN
    (re.compile(r'\b[A-Z][a-z]{2,}\b'), 'NOUN'),
    # Numbers
    (re.compile(r'\b\d+\b'), 'NUM'),
    # Catch-all → NOUN
    (re.compile(r'\b[a-z]{4,}\b'), 'NOUN'),
]

# Explicit verb lexicon — words that look like nouns but are verbs
_VERB_LEXICON = frozenset({
    'updates','measures','determines','assigns','produces','requires',
    'contains','consists','represents','includes','enables','allows',
    'helps','makes','takes','gives','uses','works','learns','trains',
    'evaluates','classifies','predicts','outputs','inputs','returns',
    'iterates','converges','initializes','calculates','computes',
    'processes','handles','manages','monitors','detects','extracts',
    'generates','creates','builds','runs','executes','performs',
    'optimizes','minimizes','maximizes','reduces','increases',
    'applies','maps','splits','merges','sorts','searches','finds',
    'groups','clusters','partitions','selects','filters','transforms',
    'normalizes','encodes','decodes','loads','saves','reads','writes',
    # Gerunds used as verbs (not noun gerunds)
    'assigning','updating','plotting','measuring','determining',
    'grouping','iterating','converging','minimizing','maximizing',
    'comparing','combining','splitting','merging','sorting',
    # Prepositions/conjunctions that sneak through
    'until','unless','whether','despite','although','without',
    'nearest','closest','farthest','optimal','minimal','maximal',
})

def pos_tag(word):
    """Lightweight regex POS tagger. Returns 'NOUN', 'ADJ', 'VERB', 'STOP', 'OTHER'."""
    w = word.lower()
    if w in STOPWORDS:
        return 'STOP'
    if w in _VERB_LEXICON:
        return 'VERB'
    # Pure verb signals by suffix
    if w.endswith(('ify','ise','ize')) and len(w) > 5:
        return 'VERB'
    # -ly = adverb
    if w.endswith('ly') and len(w) > 4:
        return 'ADV'
    for pattern, tag in _POS_RULES:
        if pattern.match(word):
            return tag
    return 'OTHER'

# ─────────────────────────────────────────────────────────────────────────────
# 3. TOKENISER
# ─────────────────────────────────────────────────────────────────────────────

def tokenise(text):
    """Return list of (word, pos) tuples, lowercase, no punctuation."""
    # Keep hyphens within words (e.g. "step-by-step")
    tokens = re.findall(r"\b[a-zA-Z][a-zA-Z0-9\-']{1,}\b", text)
    result = []
    for tok in tokens:
        # Normalise hyphenated compound → space-separated
        clean = tok.replace('-', ' ').replace("'s", '').strip().lower()
        if clean and clean not in STOPWORDS and len(clean) > 2:
            pos = pos_tag(tok)
            if pos != 'STOP':
                result.append((clean, pos))
    return result

def sentences(text):
    """Split text into sentences, handling abbreviations and bullet lists."""
    # Normalise bullet list items (lines starting with uppercase after newline)
    text = re.sub(r'\n\s*([A-Z])', r'. \1', text)
    parts = re.split(r'(?<=[.!?])\s+(?=[A-Z])', text.strip())
    return [p.strip() for p in parts if p.strip() and len(p.split()) >= 2]

# ─────────────────────────────────────────────────────────────────────────────
# 4. NOUN PHRASE CHUNKER
# ─────────────────────────────────────────────────────────────────────────────

def extract_noun_phrases(text, max_words=2):
    """
    Extract noun phrases using pattern: (ADJ|NOUN)* NOUN
    Returns list of (phrase_string, freq) sorted by freq desc.
    """
    toks = tokenise(text)
    phrases = []
    i = 0
    while i < len(toks):
        word, pos = toks[i]
        if pos in ('NOUN', 'ADJ'):
            # Greedily extend
            chunk = [word]
            j = i + 1
            while j < len(toks) and toks[j][1] in ('NOUN','ADJ') and len(chunk) < max_words:
                chunk.append(toks[j][0])
                j += 1
            # Must end with a NOUN
            if len(chunk) >= 2:
                # Find last NOUN position
                last_noun = len(chunk) - 1
                while last_noun >= 0 and toks[min(i+last_noun, len(toks)-1)][1] != 'NOUN':
                    last_noun -= 1
                if last_noun >= 1:
                    np = ' '.join(chunk[:last_noun+1])
                    if not any(w in STOPWORDS for w in np.split()):
                        phrases.append(np)
            # Also add single-word NOUN if meaningful
            if pos == 'NOUN' and word not in STOPWORDS and len(word) > 3:
                phrases.append(word)
            i = j
        else:
            i += 1

    freq = Counter(phrases)
    return freq

# ─────────────────────────────────────────────────────────────────────────────
# 5. DYNAMIC BIGRAM / TRIGRAM COLLOCATION DETECTOR
# ─────────────────────────────────────────────────────────────────────────────

def _ngrams(tokens, n):
    return [' '.join(t[0] for t in tokens[i:i+n]) for i in range(len(tokens)-n+1)]

def score_collocations(text, top_n=30):
    """
    Score bigrams & trigrams by PMI-like metric:
    score = freq(ab) / (freq(a) * freq(b)) * len_bonus
    Returns set of high-value compound strings.
    """
    toks   = tokenise(text)
    unigrams = Counter(t[0] for t in toks if t[1] in ('NOUN','ADJ'))
    bigrams  = Counter(_ngrams(toks, 2))
    trigrams = Counter(_ngrams(toks, 3))
    total    = max(sum(unigrams.values()), 1)

    # Only allow bigrams where both words are nouns/adjectives (no verbs/adverbs)
    _COLLOC_BLOCK = {'iteratively','continuously','typically','generally','usually',
                     'quickly','easily','efficiently','effectively','directly',
                     'automatically','dynamically','randomly','initially',
                     'updates','assigns','measures','determines','produces',
                     'until','after','before','during','within','between',
                     'using','having','making','taking','getting','going'}
    scored = {}
    for bg, cnt in bigrams.items():
        parts = bg.split()
        if any(p in STOPWORDS or p in _COLLOC_BLOCK or len(p) <= 2 for p in parts): continue
        if cnt < 1: continue
        # Both parts must look like nouns/adjectives
        if not all(pos_tag(p) in ('NOUN','ADJ') for p in parts): continue
        p_a = unigrams.get(parts[0], 0) / total
        p_b = unigrams.get(parts[1], 0) / total
        p_ab = cnt / total
        if p_a > 0 and p_b > 0:
            pmi   = math.log(p_ab / (p_a * p_b) + 1)
            score = pmi * cnt * math.log(len(bg)+2)
            if score > 0.01:
                scored[bg] = score

    for tg, cnt in trigrams.items():
        parts = tg.split()
        if any(p in STOPWORDS or len(p) <= 2 for p in parts): continue
        if cnt < 2: continue
        score = cnt * math.log(len(tg)+2) * 1.5
        scored[tg] = score

    top = sorted(scored, key=lambda k:-scored[k])[:top_n]
    return set(top), scored

# ─────────────────────────────────────────────────────────────────────────────
# 6. KNOWN DOMAIN COMPOUNDS (comprehensive whitelist)
# ─────────────────────────────────────────────────────────────────────────────

DOMAIN_COMPOUNDS = {
    # Machine Learning / AI
    'machine learning','deep learning','neural network','neural networks',
    'natural language processing','language processing','reinforcement learning',
    'transfer learning','model training','model deployment','model drift',
    'concept drift','data quality','data cleaning','data collection',
    'data pipeline','data analysis','data science','data preprocessing',
    'feature engineering','feature extraction','model selection',
    'model evaluation','model performance','model accuracy',
    'training data','loss function','gradient descent','cross validation',
    'confusion matrix','roc curve','decision tree','random forest',
    'support vector machine','logistic regression','linear regression',
    'principal component analysis','k means clustering','anomaly detection',
    'sentiment analysis','named entity recognition','text classification',
    'image segmentation','batch normalization','dropout regularization',
    'weight initialization','activation function','attention mechanism',
    'transformer model','language model','embedding space',
    'fine tuning','prompt engineering','zero shot learning','few shot learning',
    'overfitting','underfitting','hyperparameter tuning','backpropagation',
    'convolutional neural network','recurrent neural network',
    'generative adversarial network','variational autoencoder',
    # Data Structures / CS
    'root node','leaf node','internal node','binary tree','decision tree',
    'linked list','hash table','binary search','depth first','breadth first',
    'time complexity','space complexity','big o notation','divide conquer',
    'dynamic programming','greedy algorithm','sorting algorithm',
    'data structure','object oriented','design pattern',
    'source code','open source','version control','continuous integration',
    'software development','software engineering','agile methodology',
    # Stats / Math
    'standard deviation','probability distribution','normal distribution',
    'regression analysis','hypothesis testing','null hypothesis',
    'confidence interval','statistical significance','correlation coefficient',
    'bayes theorem','markov chain','monte carlo',
    # Cloud / DevOps
    'cloud computing','cloud platform','api integration','rest api',
    'microservices architecture','load balancing','auto scaling',
    'docker container','kubernetes cluster','continuous deployment',
    'version control','data encryption','access control','security audit',
    'resource management','deployment pipeline','production environment',
    'scalable infrastructure','performance monitoring',
    # General Science / Business
    'climate change','global warming','renewable energy','carbon emission',
    'supply chain','market analysis','risk management','financial modeling',
    'project management','stakeholder analysis','product roadmap',
    'knowledge graph','graph database','semantic web','ontology mapping',
}

# ─────────────────────────────────────────────────────────────────────────────
# 7. MAIN TERM EXTRACTION WITH TF-IDF
# ─────────────────────────────────────────────────────────────────────────────

def extract_terms(text, dynamic_compounds=None):
    """
    Extract all candidate terms from text.
    Returns {term: raw_count} using NP chunking + domain compounds + dynamic.
    """
    counts = defaultdict(float)
    lower  = text.lower()

    # Step 1: Domain compound matches (highest priority, weight 3)
    matched_spans = set()
    for comp in sorted(DOMAIN_COMPOUNDS, key=len, reverse=True):
        for m in re.finditer(re.escape(comp), lower):
            span = (m.start(), m.end())
            # Avoid overlapping matches
            if not any(s <= span[0] < e or s <= span[1] <= e for s,e in matched_spans):
                counts[comp] += 3
                matched_spans.add(span)

    # Step 2: Dynamic collocations (weight 2)
    if dynamic_compounds:
        for comp in dynamic_compounds:
            for m in re.finditer(re.escape(comp), lower):
                span = (m.start(), m.end())
                if not any(s <= span[0] < e or s <= span[1] <= e for s,e in matched_spans):
                    counts[comp] += 2
                    matched_spans.add(span)

    # Step 3: Noun phrases from chunker (weight based on length)
    np_freq = extract_noun_phrases(text)
    # Verb-like words that invalidate a noun phrase
    _NP_VERB_WORDS = {'represent','represents','consist','consists','contains',
                      'includes','works','uses','helps','enables','allows',
                      'makes','like','called','known','used','based',
                      'values','tests','flowchart','where','which','that',
                      'attribute','encompasses','normalizing','numerical',
                      'handling','missing','module','encompasses',
                      'predictions','decisions','structures',
                      'nearest','assigning','plotting','convergence',
                      'centroids','inertia','clusters','points'}
    for np_str, freq in np_freq.items():
        np_lower = np_str.lower()
        np_words = set(np_lower.split())
        # Skip if contains a verb-like word or is >3 tokens (too long/noisy)
        if np_words & _NP_VERB_WORDS: continue
        if len(np_lower.split()) > 3: continue
        already = any(np_lower in comp or comp in np_lower
                      for comp in counts if ' ' in comp)
        if not already and not any(w in STOPWORDS for w in np_lower.split()):
            weight = math.log(len(np_str.split()) + 1) + 0.5
            counts[np_str.lower()] += freq * weight

    # Step 4: Single important nouns not yet captured
    toks = tokenise(text)
    for word, pos in toks:
        if pos == 'NOUN' and word not in STOPWORDS and len(word) > 3:
            # Only add if not already part of a known compound
            if not any(word in comp.split() for comp in counts if ' ' in comp):
                counts[word] += 0.8

    return dict(counts)


def tfidf_score(term_counts, all_doc_counts, position_weights=None):
    """
    Score terms using TF-IDF with:
    - Length bonus (longer = more specific)
    - Compound bonus (multi-word = more informative)
    - Position weight (terms appearing early score higher)
    """
    N      = max(len(all_doc_counts), 1)
    scored = {}
    total  = sum(term_counts.values()) or 1

    for term, cnt in term_counts.items():
        tf  = cnt / total
        df  = sum(1 for doc in all_doc_counts if term in doc)
        idf = math.log((N + 1) / (df + 1)) + 1.0

        # Bonuses
        words        = term.split()
        len_bonus    = math.log(len(term) + 2) / 1.5
        compound_bonus = 1.4 if len(words) > 1 else 1.0
        pos_weight   = position_weights.get(term, 1.0) if position_weights else 1.0

        scored[term] = tf * idf * len_bonus * compound_bonus * pos_weight

    return scored


def compute_position_weights(text, terms):
    """Terms appearing early in text get a slight boost."""
    lower  = text.lower()
    length = max(len(lower), 1)
    weights = {}
    for term in terms:
        idx = lower.find(term)
        if idx >= 0:
            # Earlier = higher weight: 1.0 → 1.3 scale
            weights[term] = 1.0 + 0.3 * (1 - idx / length)
        else:
            weights[term] = 1.0
    return weights

# ─────────────────────────────────────────────────────────────────────────────
# 8. CO-OCCURRENCE RELATIONSHIP EXTRACTOR
# ─────────────────────────────────────────────────────────────────────────────

# Verb patterns that signal a relationship between concepts
_RELATION_PATTERNS = [
    (re.compile(r'(\w[\w\s]+)\s+(?:is|are|was)\s+(?:a|an|the)?\s*(\w[\w\s]+)', re.I), 'is a'),
    (re.compile(r'(\w[\w\s]+)\s+(?:consists?\s+of|contains?|includes?|comprises?)\s+(\w[\w\s]+)', re.I), 'contains'),
    (re.compile(r'(\w[\w\s]+)\s+(?:represents?|stands?\s+for)\s+(\w[\w\s]+)', re.I), 'represents'),
    (re.compile(r'(\w[\w\s]+)\s+(?:uses?|utilizes?|employs?|applies?)\s+(\w[\w\s]+)', re.I), 'uses'),
    (re.compile(r'(\w[\w\s]+)\s+(?:enables?|allows?|helps?|supports?)\s+(\w[\w\s]+)', re.I), 'enables'),
    (re.compile(r'(\w[\w\s]+)\s+(?:part\s+of|belongs?\s+to|within)\s+(\w[\w\s]+)', re.I), 'part of'),
    (re.compile(r'(\w[\w\s]+)\s+(?:leads?\s+to|results?\s+in|produces?)\s+(\w[\w\s]+)', re.I), 'leads to'),
    (re.compile(r'(\w[\w\s]+)\s+(?:based\s+on|derived\s+from|built\s+on)\s+(\w[\w\s]+)', re.I), 'based on'),
    (re.compile(r'(\w[\w\s]+)\s+(?:compared\s+to|versus|vs\.?)\s+(\w[\w\s]+)', re.I), 'versus'),
    (re.compile(r'(\w[\w\s]+)\s+(?:type\s+of|kind\s+of|form\s+of)\s+(\w[\w\s]+)', re.I), 'type of'),
]

def extract_relationships(text, top_concepts):
    """
    Find explicit relationships between top concepts in text.
    Returns list of (concept_a, relation_label, concept_b).
    """
    concept_set = {c.lower() for c in top_concepts}
    found = []
    sents_list = sentences(text)

    for sent in sents_list:
        for pattern, rel_label in _RELATION_PATTERNS:
            for m in pattern.finditer(sent):
                a = m.group(1).strip().lower()
                b = m.group(2).strip().lower()
                # Check if either end is a known concept or contains one
                a_match = next((c for c in concept_set if c in a or a in c), None)
                b_match = next((c for c in concept_set if c in b or b in c), None)
                if a_match and b_match and a_match != b_match:
                    found.append((a_match, rel_label, b_match))

    return found

# ─────────────────────────────────────────────────────────────────────────────
# 9. SECTION DETECTION (improved)
# ─────────────────────────────────────────────────────────────────────────────

_HEADING_PATTERNS = re.compile(
    r'^(?:'
    r'\d+[\d\.]*\s+\w|'                        # "1. Introduction"
    r'#+\s+\w|'                                 # "## Section"
    r'(?:Best Practices?|Challenges?|Introduction|Conclusion|Overview|'
    r'Background|Results?|Discussion|Methods?|Approach|Deployment|'
    r'Monitoring|Security|Integration|Summary|Setup|Architecture|'
    r'Components?|Pipeline|Evaluation|Applications?|Advantages?|'
    r'Disadvantages?|Limitations?|Examples?|Types?|Properties|'
    r'Characteristics?|Structure|Algorithm|Implementation)'
    r'\b(?!.*:\s*\S))',                          # not followed by colon content
    re.IGNORECASE
)

# Verbs that indicate a sentence, not a heading title
_HEADING_VERB_RE = re.compile(
    r'\b(represent|represents|consist|consists|contains|includes|works|uses|'
    r'helps|enables|allows|produces|requires|defines|describes|refers|belong)\b',
    re.IGNORECASE
)

def _is_section_heading(line):
    s = line.strip()
    if not s or len(s) > 80: return False
    # Lines containing typical sentence verbs are body text, not headings
    if _HEADING_VERB_RE.search(s): return False
    # Lines ending in colon are sub-labels
    if s.rstrip().endswith(':') and len(s.split()) <= 6: return True
    if re.search(r':\s+\S', s): return False
    if _HEADING_PATTERNS.match(s): return True
    words = s.split()
    return (2 <= len(words) <= 8
            and not s.rstrip().endswith('.')
            and not re.search(r'[,;]', s)
            and sum(1 for c in s if c.isupper()) >= 1)

def detect_sections(text):
    """
    Robust section detection. Returns [(title, body), ...].
    Handles: numbered headings, markdown headings, keyword headings,
    bullet-point structures, and fallback sentence chunking.
    """
    lines = text.splitlines()
    result = []
    cur_title, cur_body = 'Overview', []

    # Pre-pass: insert breaks before headings
    processed = []
    for line in lines:
        if _is_section_heading(line.strip()) and line.strip():
            if cur_body:
                result.append((cur_title, ' '.join(cur_body)))
                cur_body = []
            cur_title = re.sub(r'^[#\d\.\s]+', '', line).strip()[:45] or line.strip()[:45]
        else:
            body_line = line.strip()
            # Detect inline bullet definitions like "Internal nodes represent X"
            # These should NOT become section titles
            if body_line:
                cur_body.append(body_line)

    if cur_body:
        result.append((cur_title, ' '.join(cur_body)))

    # Fallback: chunk into sentence groups
    if len(result) <= 1:
        sents = sentences(text)
        n = max(2, len(sents) // 4)
        result = [
            (f'Part {i+1}', ' '.join(sents[i*n:(i+1)*n]))
            for i in range(min(5, math.ceil(len(sents)/n)))
            if sents[i*n:(i+1)*n]
        ]

    return result[:7]

# ─────────────────────────────────────────────────────────────────────────────
# 10. MASTER PIPELINE
# ─────────────────────────────────────────────────────────────────────────────

def extract_concepts(text):
    """
    Full NLP pipeline. Returns:
    {
      'global_keywords': [(term, score), ...],
      'sections': [{'title': str, 'keywords': [(term, score), ...]}, ...],
      'relationships': [(a, label, b), ...]
    }
    """
    # Detect dynamic collocations from this specific text
    dyn_compounds, dyn_scores = score_collocations(text, top_n=20)

    # Section detection
    sects = detect_sections(text)

    # Per-section term extraction
    all_tc = [extract_terms(body, dyn_compounds) for _, body in sects]

    # Compute position weights per section
    result_sections = []
    for i, (title, body) in enumerate(sects):
        tc = all_tc[i]
        if not tc: continue
        pw = compute_position_weights(body, list(tc.keys()))
        sc = tfidf_score(tc, all_tc, pw)
        ranked = sorted(sc, key=lambda t: -sc[t])
        # Filter noise: must score above threshold and not be stopword
        deduped = []
        for t in ranked:
            if sc.get(t,0) <= 0.005: continue
            if all(w in STOPWORDS for w in t.split()): continue
            if len(t) <= 2: continue
            dominated = any(t != chosen and t in chosen for chosen,_ in deduped)
            if not dominated:
                deduped.append((t, sc[t]))
            if len(deduped) >= 5: break
        _VERB_TOKENS2 = {'consist','consists','works','like','makes','called',
                          'used','based','where','which','that','helps','using',
                          'encompasses','normalizing','numerical','handling',
                          'missing','module','attribute','values','tests'}
        kws = []
        for t,s in deduped:
            words = t.split()
            if any(w in _VERB_TOKENS2 for w in words): continue
            if len(words) >= 3 and t not in DOMAIN_COMPOUNDS: continue
            kws.append((t,s))
        if kws:
            result_sections.append({'title': title, 'keywords': kws})

    # Global keywords: full-text TF-IDF against per-sentence corpus
    sents_list = sentences(text)
    sent_tcs   = [extract_terms(s, dyn_compounds) for s in sents_list]
    full_tc    = extract_terms(text, dyn_compounds)
    pw_global  = compute_position_weights(text, list(full_tc.keys()))
    global_sc  = tfidf_score(full_tc, sent_tcs, pw_global)
    global_ranked = sorted(global_sc, key=lambda t: -global_sc[t])
    # Remove sub-term noise: if term A is contained in higher-ranked term B, drop A
    deduped_global = []
    for t in global_ranked:
        if global_sc.get(t,0) <= 0.01: continue
        if all(w in STOPWORDS for w in t.split()): continue
        if len(t) <= 2: continue
        # Skip if this term is just a subset of a better-ranked compound already chosen
        dominated = any(t != chosen and t in chosen for chosen, _ in deduped_global)
        if not dominated:
            deduped_global.append((t, global_sc[t]))
        if len(deduped_global) >= 10: break
    # Final quality gate
    _VERB_TOKENS = {'consist','consists','works','like','makes','called',
                    'used','based','where','which','that','helps','using',
                    'encompasses','normalizing','numerical','handling','missing',
                    'module','attribute','values','tests'}
    global_kws = []
    for t,s in deduped_global:
        words = t.split()
        if any(w in _VERB_TOKENS for w in words): continue
        # Reject 3+ word phrases unless they are known domain compounds
        if len(words) >= 3 and t not in DOMAIN_COMPOUNDS: continue
        global_kws.append((t,s))

    # Relationship extraction using top concepts
    top_terms = [t for t, _ in global_kws[:15]]
    for sec in result_sections:
        for t, _ in sec['keywords']:
            if t not in top_terms:
                top_terms.append(t)
    rels = extract_relationships(text, top_terms)

    return {
        'global_keywords': global_kws,
        'sections': result_sections,
        'relationships': rels,
    }


def extract_keywords_flat(text):
    """Flat deduplicated keyword list for sidebar / stats."""
    c = extract_concepts(text)
    seen, flat = set(), []
    for w, _ in c['global_keywords']:
        if w not in seen:
            flat.append(w); seen.add(w)
    for sec in c['sections']:
        for w, _ in sec['keywords']:
            if w not in seen:
                flat.append(w); seen.add(w)
    return flat[:28]
