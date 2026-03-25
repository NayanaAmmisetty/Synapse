from flask import Flask, render_template, request, jsonify, session, redirect, url_for
import sqlite3, hashlib, json, re, math, random
from collections import defaultdict
from datetime import datetime

# ── NLP Engine 
from nlp_engine import (
    extract_concepts,
    extract_keywords_flat,
    DOMAIN_COMPOUNDS,
)

app = Flask(__name__)
app.secret_key = 'synapse_secret_2024'
DB_PATH = 'synapse.db'

# ── Edge relationship labels 
EDGE_LABELS = {
    'global':   ['relates to', 'part of', 'connects', 'links'],
    'section':  ['contains', 'covers', 'includes', 'involves'],
    'leaf':     ['defines', 'describes', 'supports', 'enables'],
    'semantic': ['similar to', 'related', 'see also'],
    'bridge':   ['cross-links', 'bridges', 'ties'],
}

# ── Graph builder
def build_clustered_graph(concepts):
    """
    Builds a clustered concept-map graph from NLP concepts.
    Uses extracted relationships to create meaningful edge labels.
      hub     — top global keyword, central node
      global  — secondary global keywords, ring around hub
      section — one per detected section
      leaf    — section-specific keywords
    Edge types: global, section, leaf, semantic, bridge
    """
    nodes, edges = [], []
    seen_edges   = set()
    node_id      = 0

    # Index relationships for lookup: (a, b) -> label
    rel_map = {}
    for a, lbl, b in concepts.get('relationships', []):
        rel_map[(a, b)] = lbl
        rel_map[(b, a)] = lbl  # bidirectional lookup

    def find_rel_label(term_a, term_b, etype):
        a, b = term_a.lower(), term_b.lower()
        # Check exact and partial matches in relationship map
        for (ra, rb), lbl in rel_map.items():
            if (a in ra or ra in a) and (b in rb or rb in b):
                return lbl
        return random.choice(EDGE_LABELS.get(etype, ['relates to']))

    def add_edge(a, b, etype='spoke', label_a=None, label_b=None):
        key = (min(a, b), max(a, b))
        if key not in seen_edges:
            seen_edges.add(key)
            # Try to find a relationship label from NLP extraction
            lbl = None
            if label_a and label_b:
                lbl = find_rel_label(label_a, label_b, etype)
            if not lbl:
                lbl = random.choice(EDGE_LABELS.get(etype, ['relates to']))
            edges.append({'from': a, 'to': b, 'type': etype, 'label': lbl})

    def add_node(label, ntype, score=1.0, cluster=None, props=None):
        nonlocal node_id
        n = {'id': node_id, 'label': label.replace('_', ' '),
             'type': ntype, 'score': round(score, 4),
             'cluster': cluster, 'properties': props or {}}
        nodes.append(n); node_id += 1
        return n['id']

    global_kws = concepts['global_keywords']
    sections   = concepts['sections']
    if not global_kws and not sections:
        return [], []

    # ── Central hub 
    hub_label = global_kws[0][0] if global_kws else sections[0]['keywords'][0][0]
    hub_score = global_kws[0][1] if global_kws else 1.0
    hub_id    = add_node(hub_label, 'hub', score=hub_score,
                         props={'type': 'Central Concept', 'relevance': 'primary'})
    used = {hub_label}

    # ── Secondary global keywords
    g_ids = []
    for w, sc in global_kws[1:5]:
        if w in used: continue
        gid = add_node(w, 'global', score=sc,
                       props={'type': 'Key Theme', 'relevance': f'{sc:.3f}'})
        add_edge(hub_id, gid, 'global', hub_label, w)
        g_ids.append((gid, w)); used.add(w)

    # ── Section clusters 
    for ci, sec in enumerate(sections):
        raw   = re.sub(r'^[\d\.\s#]+', '', sec['title']).strip()
        tw    = [w for w in raw.split()
                 if w.lower() not in {'and','the','of','for','in','to','a','an','with','by'}]
        title = ' '.join(tw[:3])[:28] or raw[:28]

        sec_hub_id = add_node(title, 'section', score=0.7, cluster=ci,
                              props={'type': 'Section', 'topic': title})
        add_edge(hub_id, sec_hub_id, 'section', hub_label, title)

        leaf_ids = []
        for w, sc in sec['keywords']:
            if w in used: continue
            lid = add_node(w, 'leaf', score=sc, cluster=ci,
                           props={'type': 'Concept', 'section': title,
                                  'relevance': f'{sc:.3f}'})
            add_edge(sec_hub_id, lid, 'leaf', title, w)
            leaf_ids.append((lid, w)); used.add(w)

        # Semantic cross-links: leaves sharing 5-char stem
        for i in range(len(leaf_ids)):
            for j in range(i+1, len(leaf_ids)):
                s1 = leaf_ids[i][1].replace(' ', '')[:5]
                s2 = leaf_ids[j][1].replace(' ', '')[:5]
                if len(s1) == 5 and s1 == s2:
                    add_edge(leaf_ids[i][0], leaf_ids[j][0], 'semantic',
                             leaf_ids[i][1], leaf_ids[j][1])

        # Bridge: section hub ↔ nearest global keyword
        if ci < len(g_ids):
            g_id, g_label = g_ids[ci]
            add_edge(sec_hub_id, g_id, 'bridge', title, g_label)

    # ── Explicit relationship edges from NLP 
    # Wire up any extracted relationships between existing nodes
    label_to_id = {n['label'].lower(): n['id'] for n in nodes}
    for a, lbl, b in concepts.get('relationships', []):
        a_id = next((label_to_id[k] for k in label_to_id if a in k or k in a), None)
        b_id = next((label_to_id[k] for k in label_to_id if b in k or k in b), None)
        if a_id is not None and b_id is not None and a_id != b_id:
            key = (min(a_id, b_id), max(a_id, b_id))
            if key not in seen_edges:
                seen_edges.add(key)
                edges.append({'from': a_id, 'to': b_id, 'type': 'relation', 'label': lbl})

    return nodes, edges


# ── Chatbot 
def chatbot_answer(question, graph_context):
    """Rule-based smart chatbot using graph context."""
    q = question.lower().strip()
    nodes   = graph_context.get('nodes', [])
    edges   = graph_context.get('edges', [])
    content = graph_context.get('content', '')
    title   = graph_context.get('title', 'this graph')

    node_labels = [n['label'] for n in nodes]
    hub_nodes   = [n for n in nodes if n['type']=='hub']
    sec_nodes   = [n for n in nodes if n['type']=='section']
    leaf_nodes  = [n for n in nodes if n['type']=='leaf']
    global_nodes= [n for n in nodes if n['type']=='global']

    hub_label   = hub_nodes[0]['label'] if hub_nodes else 'the main concept'

    # ── What is this about / summarise
    if any(w in q for w in ['what is this','what is the graph','summarize','summary','about','overview','explain']):
        sections_str = ', '.join([n['label'] for n in sec_nodes[:4]])
        themes_str   = ', '.join([n['label'] for n in global_nodes[:3]])
        return (f"📊 **{title}** is centred around **{hub_label}**.\n\n"
                f"It covers **{len(sec_nodes)} main sections**: {sections_str}.\n\n"
                f"Key themes running through the graph include: {themes_str}.\n\n"
                f"The graph has **{len(nodes)} concept nodes** and **{len(edges)} relationships**.")

    # ── How many nodes/edges 
    if any(w in q for w in ['how many','count','total','number of']):
        if 'node' in q or 'concept' in q:
            return f"🔵 This graph has **{len(nodes)} nodes** — {len(hub_nodes)} hub, {len(sec_nodes)} sections, {len(global_nodes)} key themes, and {len(leaf_nodes)} detail concepts."
        if 'edge' in q or 'connection' in q or 'link' in q or 'relation' in q:
            edge_types = defaultdict(int)
            for e in edges: edge_types[e['type']]+=1
            summary = ', '.join(f"{v} {k}" for k,v in edge_types.items())
            return f"🔗 This graph has **{len(edges)} connections**: {summary}."
        if 'section' in q or 'cluster' in q or 'topic' in q:
            return f"📁 The graph is organised into **{len(sec_nodes)} sections/clusters**."

    # ── What are the main topics / sections 
    if any(w in q for w in ['main topic','main section','section','cluster','topic','chapter']):
        if sec_nodes:
            items = '\n'.join([f"  • **{n['label']}**" for n in sec_nodes])
            return f"📁 The **{len(sec_nodes)} sections** in this graph are:\n\n{items}"
        return "No distinct sections were detected in this graph."

    # ── What are the key concepts / keywords 
    if any(w in q for w in ['key concept','keyword','important','concept','theme','main idea']):
        all_key = [hub_label] + [n['label'] for n in global_nodes] + [n['label'] for n in leaf_nodes[:6]]
        items = '\n'.join([f"  • {k}" for k in all_key[:10]])
        return f"🔑 **Key concepts** in this graph:\n\n{items}"

    # ── What connects to X 
    for node in nodes:
        if node['label'].lower() in q and any(w in q for w in ['connect','link','related','neighbour','neighbor','adjacent']):
            nid = node['id']
            connected_ids = [e['to'] if e['from']==nid else e['from'] for e in edges if nid in (e['from'],e['to'])]
            connected_labels = [n['label'] for n in nodes if n['id'] in connected_ids]
            if connected_labels:
                items = ', '.join([f"**{l}**" for l in connected_labels])
                return f"🔗 **{node['label']}** is connected to: {items}."
            return f"**{node['label']}** has no connections in this graph."

    # ── Does graph contain X
    for node in nodes:
        if node['label'].lower() in q:
            props = node.get('properties', {})
            props_str = ', '.join([f"{k}: {v}" for k,v in props.items()]) if props else 'no extra properties'
            return (f"✅ Yes, **{node['label']}** is in the graph.\n\n"
                    f"**Type**: {node['type']} | **Score**: {node['score']}\n"
                    f"**Properties**: {props_str}")

    # ── Relationships / edges 
    if any(w in q for w in ['relationship','relation','edge','connection','link','between']):
        sample = edges[:5]
        items  = '\n'.join([f"  • **{next((n['label'] for n in nodes if n['id']==e['from']),'?')}** → _{e['label']}_ → **{next((n['label'] for n in nodes if n['id']==e['to']),'?')}**"
                            for e in sample])
        return f"🔗 Sample relationships in this graph:\n\n{items}\n\n...and {max(0,len(edges)-5)} more."

    # ── Hub / central node ────────────────────────────────────────────────────
    if any(w in q for w in ['central','hub','main node','root','centre','center','primary']):
        hub_connections = len([e for e in edges if hub_nodes[0]['id'] in (e['from'],e['to'])]) if hub_nodes else 0
        return (f"🎯 The **central hub** of this graph is **{hub_label}**.\n\n"
                f"It has **{hub_connections} direct connections** and represents the primary topic of the text.")

    # ── Help ──────────────────────────────────────────────────────────────────
    if any(w in q for w in ['help','what can you','commands','options']):
        return ("💡 **What I can help with:**\n\n"
                "• *Summarize this graph* — get an overview\n"
                "• *What are the main sections?* — list clusters\n"
                "• *What connects to [concept]?* — explore links\n"
                "• *How many nodes/edges?* — get stats\n"
                "• *What are the key concepts?* — list important terms\n"
                "• *Is [concept] in the graph?* — find a node\n"
                "• *What is the central hub?* — find the root")

    # ── Fallback ──────────────────────────────────────────────────────────────
    close_matches = [n['label'] for n in nodes if any(word in n['label'].lower() for word in q.split() if len(word)>3)]
    if close_matches:
        return (f"🔍 I found these related concepts in the graph: **{', '.join(close_matches[:4])}**.\n\n"
                f"Try asking: *'What connects to {close_matches[0]}?'* or *'Summarize this graph'*.")
    return (" I couldn't find a specific answer. Try asking:\n\n"
            "• *Summarize this graph*\n• *What are the main sections?*\n"
            "• *How many nodes are there?*\n• *Help*")

# ── Database 
def get_db():
    conn=sqlite3.connect(DB_PATH); conn.row_factory=sqlite3.Row; return conn

def init_db():
    conn=get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS graphs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            keywords TEXT NOT NULL,
            nodes TEXT NOT NULL,
            edges TEXT NOT NULL,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
    ''')
    conn.commit(); conn.close()

def hash_pw(p): return hashlib.sha256(p.encode()).hexdigest()

# ── Auth 
@app.route('/')
def index(): return redirect(url_for('dashboard') if 'user_id' in session else url_for('login'))

@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='GET': return render_template('login.html')
    d=request.get_json(); u,p=d.get('username','').strip(),d.get('password','')
    if not u or not p: return jsonify({'success':False,'message':'All fields required'})
    conn=get_db()
    row=conn.execute('SELECT * FROM users WHERE username=? AND password=?',(u,hash_pw(p))).fetchone()
    conn.close()
    if row:
        session['user_id']=row['id']; session['username']=row['username']
        return jsonify({'success':True})
    return jsonify({'success':False,'message':'Invalid credentials'})

@app.route('/register',methods=['GET','POST'])
def register():
    if request.method=='GET': return render_template('register.html')
    d=request.get_json(); u,e,p=d.get('username','').strip(),d.get('email','').strip(),d.get('password','')
    if not u or not e or not p: return jsonify({'success':False,'message':'All fields required'})
    if len(p)<6: return jsonify({'success':False,'message':'Password min 6 chars'})
    conn=get_db()
    try:
        conn.execute('INSERT INTO users (username,email,password) VALUES (?,?,?)',(u,e,hash_pw(p)))
        conn.commit()
        row=conn.execute('SELECT * FROM users WHERE username=?',(u,)).fetchone()
        session['user_id']=row['id']; session['username']=row['username']
        conn.close(); return jsonify({'success':True})
    except sqlite3.IntegrityError:
        conn.close(); return jsonify({'success':False,'message':'Username or email already taken'})

@app.route('/logout')
def logout(): session.clear(); return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session: return redirect(url_for('login'))
    return render_template('dashboard.html',username=session['username'])

# ── Generate 
@app.route('/api/generate',methods=['POST'])
def generate():
    if 'user_id' not in session: return jsonify({'success':False,'message':'Not authenticated'}),401
    d=request.get_json()
    content=d.get('content','').strip()
    title=d.get('title','').strip() or f"Graph {datetime.now().strftime('%b %d, %H:%M')}"
    if len(content)<20: return jsonify({'success':False,'message':'Please enter at least 20 characters'})
    concepts=extract_concepts(content)
    keywords=extract_keywords_flat(content)
    if not keywords: return jsonify({'success':False,'message':'No meaningful concepts found.'})
    nodes,edges=build_clustered_graph(concepts)
    if len(nodes)<2: return jsonify({'success':False,'message':'Could not build graph. Add more context.'})
    conn=get_db()
    cur=conn.execute('INSERT INTO graphs (user_id,title,content,keywords,nodes,edges) VALUES (?,?,?,?,?,?)',
        (session['user_id'],title,content,json.dumps(keywords),json.dumps(nodes),json.dumps(edges)))
    gid=cur.lastrowid; conn.commit(); conn.close()
    return jsonify({'success':True,'graph_id':gid,'title':title,'keywords':keywords,
                    'nodes':nodes,'edges':edges,'sections':[s['title'] for s in concepts['sections']]})

# ── Graphs CRUD
@app.route('/api/graphs')
def get_graphs():
    if 'user_id' not in session: return jsonify({'success':False}),401
    conn=get_db()
    rows=conn.execute('SELECT id,title,created_at,keywords FROM graphs WHERE user_id=? ORDER BY created_at DESC',
                      (session['user_id'],)).fetchall(); conn.close()
    return jsonify({'success':True,'graphs':[{'id':r['id'],'title':r['title'],
        'created_at':r['created_at'],'keyword_count':len(json.loads(r['keywords'])),
        'preview_keywords':json.loads(r['keywords'])[:3]} for r in rows]})

@app.route('/api/graphs/<int:gid>')
def get_graph(gid):
    if 'user_id' not in session: return jsonify({'success':False}),401
    conn=get_db()
    row=conn.execute('SELECT * FROM graphs WHERE id=? AND user_id=?',(gid,session['user_id'])).fetchone()
    conn.close()
    if not row: return jsonify({'success':False,'message':'Not found'}),404
    return jsonify({'success':True,'id':row['id'],'title':row['title'],'content':row['content'],
                    'keywords':json.loads(row['keywords']),'nodes':json.loads(row['nodes']),
                    'edges':json.loads(row['edges']),'created_at':row['created_at']})

@app.route('/api/graphs/<int:gid>',methods=['DELETE'])
def delete_graph(gid):
    if 'user_id' not in session: return jsonify({'success':False}),401
    conn=get_db()
    conn.execute('DELETE FROM graphs WHERE id=? AND user_id=?',(gid,session['user_id']))
    conn.commit(); conn.close(); return jsonify({'success':True})

# ── Chatbot 
@app.route('/api/chat',methods=['POST'])
def chat():
    if 'user_id' not in session: return jsonify({'success':False}),401
    d=request.get_json()
    question=d.get('message','').strip()
    gid=d.get('graph_id')
    if not question: return jsonify({'success':False,'message':'Empty message'})
    graph_ctx={'nodes':[],'edges':[],'content':'','title':''}
    if gid:
        conn=get_db()
        row=conn.execute('SELECT * FROM graphs WHERE id=? AND user_id=?',(gid,session['user_id'])).fetchone()
        conn.close()
        if row:
            graph_ctx={'nodes':json.loads(row['nodes']),'edges':json.loads(row['edges']),
                       'content':row['content'],'title':row['title']}
    answer=chatbot_answer(question,graph_ctx)
    return jsonify({'success':True,'answer':answer})

if __name__=='__main__':
    init_db(); app.run(debug=True,port=5000)
