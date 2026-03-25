# 🧠 Synapse — Knowledge Graph AI

## Quick Start
```bash
pip install flask
python app.py
# Open: http://localhost:5000
```

## Project Structure
```
synapse/
├── app.py           ← Flask backend, graph builder, chatbot, auth
├── nlp_engine.py    ← Professional NLP engine (no external libraries)
├── requirements.txt ← Just Flask
├── templates/
│   ├── login.html
│   ├── register.html
│   └── dashboard.html
└── static/
    ├── css/style.css
    └── js/dashboard.js
```

## NLP Engine Features (nlp_engine.py)
- Regex-based POS tagger with 200+ verb lexicon
- Noun phrase chunker: (ADJ|NOUN)* NOUN patterns
- Dynamic bigram/trigram collocation scoring (PMI-based)
- 90+ domain compound whitelist (ML, CS, DevOps, Science)
- TF-IDF with position bias, length bonus, compound bonus
- Co-occurrence relationship extractor (10 verb patterns)
- Section detection with heading heuristics
- Deduplication and quality gates

## Features
- Clustered knowledge graph with labelled edges from NLP
- Semantic relationship edges (is-a, contains, represents, uses…)
- Synapse AI chatbot for graph Q&A
- Table view, Dark/Light mode, Export (JSON/CSV/Markdown)
- Multi-user with session auth
