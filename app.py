import os, json, sqlite3, secrets, io, csv, hmac
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, request, jsonify, render_template, session, redirect, url_for, send_file
from google.oauth2 import id_token
from google.auth.transport import requests as google_requests
from werkzeug.middleware.proxy_fix import ProxyFix
import qrcode

app=Flask(__name__)
app.secret_key=os.environ.get('SECRET_KEY') or secrets.token_hex(32)
app.wsgi_app=ProxyFix(app.wsgi_app,x_proto=1,x_host=1)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.environ.get('RENDER')=='true', MAX_CONTENT_LENGTH=150000)
DBURL=os.environ.get('DATABASE_URL','')
if DBURL.startswith('postgres://'):DBURL='postgresql://'+DBURL[11:]
IS_PG=bool(DBURL)

QUIZ=[
 {'q':'The narrator describes Mr. Kelada as someone he dislikes before knowing him well. What does that reveal?', 'answers':['The narrator is completely objective','The narrator may be influenced by prejudice','Mr. Kelada is definitely dishonest','Mr. Ramsay dislikes everybody'], 'correct':1, 'why':'The narrator begins with negative assumptions. We must distinguish his impressions from facts.'},
 {'q':'Which event most clearly complicates our first impression of Mr. Kelada?', 'answers':['He enjoys organizing activities','He talks about many subjects','He sacrifices his pride and money to protect Mrs. Ramsay','He owns many suitcases'], 'correct':2, 'why':'His choice during the pearl dispute suggests compassion and self-sacrifice.'},
 {'q':'During the pearl dispute, why does Mr. Kelada deliberately say he was mistaken?', 'answers':['He discovers the pearls really are fake','He wants Mr. Ramsay to win at all costs','He realizes the truth could embarrass Mrs. Ramsay','He no longer understands pearls'], 'correct':2,'why':'The story strongly implies he knows the pearls are real and chooses to protect Mrs. Ramsay.'},
 {'q':'Which statement is an inference rather than a directly observed action?', 'answers':['Mr. Kelada loses the bet','Mr. Kelada gives Mr. Ramsay money','Mr. Kelada speaks during the discussion','Mr. Kelada acts out of kindness'], 'correct':3,'why':'Kindness is an interpretation of his actions; the other statements describe events.'},
 {'q':'What is an important irony in the ending?', 'answers':['The narrator becomes a pearl expert','The man mocked as a know-all reveals admirable character','Mr. Ramsay becomes the narrator','The ship returns to port'], 'correct':1,'why':'The character judged negatively shows unexpected integrity, challenging the narrator and reader.'},
 {'q':'Which argument is strongest in a literary courtroom?', 'answers':['Everyone dislikes him, so he must be guilty','My friend said Kelada is annoying','He must be perfect because he protects Mrs. Ramsay','His actions in the pearl incident challenge the narrator’s negative judgment'], 'correct':3,'why':'The strongest interpretation uses specific textual evidence and recognizes complexity.'}
]
ROLES=['Prosecutor','Defense Lawyer','Mr. Kelada (Witness)','Narrator (Witness)','Mrs. Ramsay (Witness)','Mr. Ramsay (Witness)','Juror','Judge / Moderator']

def conn():
 if IS_PG:
  import psycopg
  return psycopg.connect(DBURL)
 c=sqlite3.connect(os.environ.get('SQLITE_PATH','/tmp/kelada-courtroom.sqlite'),timeout=15)
 c.row_factory=sqlite3.Row
 return c

def sql(q):return q.replace('?','%s') if IS_PG else q

def init_db():
 with conn() as c:
  c.execute(sql('''CREATE TABLE IF NOT EXISTS students (id TEXT PRIMARY KEY, display_name TEXT NOT NULL, role TEXT NOT NULL, stance TEXT DEFAULT '', answers TEXT DEFAULT '{}', quiz TEXT DEFAULT '{}', created_at TEXT, updated_at TEXT)'''))
  try:
   c.execute("ALTER TABLE students ADD COLUMN vote TEXT DEFAULT ''")
  except Exception:
   pass
init_db()

def all_rows():
 with conn() as c:
  cur=c.execute('SELECT * FROM students ORDER BY created_at ASC')
  return [dict(zip([z.name for z in cur.description],r)) if IS_PG else dict(r) for r in cur.fetchall()]

def get_row(sid):
 with conn() as c:
  cur=c.execute(sql('SELECT * FROM students WHERE id=?'),(sid,))
  r=cur.fetchone()
  if not r:return None
  return dict(zip([z.name for z in cur.description],r)) if IS_PG else dict(r)

def parse(r):
 d={**r,'answers':json.loads(r['answers'] or '{}'),'quiz':json.loads(r['quiz'] or '{}'),'vote':r.get('vote') or ''}
 d['score']=sum(1 for k,v in d['quiz'].items() if k.isdigit() and 0<=int(k)<len(QUIZ) and v==QUIZ[int(k)]['correct'])
 d['attempted']=sum(1 for k in d['quiz'] if k.isdigit() and 0<=int(k)<len(QUIZ))
 return d

def auth(f):
 @wraps(f)
 def inner(*a,**kw):
  if not session.get('teacher'):return jsonify(error='Teacher login required'),401
  return f(*a,**kw)
 return inner

@app.get('/')
def home():return redirect(url_for('teacher'))
@app.get('/student')
def student_entry():return render_template('student.html',roles=ROLES,quiz=[{'q':x['q'],'answers':x['answers']} for x in QUIZ])
@app.get('/teacher')
def teacher():return render_template('teacher.html',configured=bool(os.environ.get('GOOGLE_CLIENT_ID') and os.environ.get('TEACHER_EMAIL')),google_client_id=os.environ.get('GOOGLE_CLIENT_ID',''),demo_quiz=QUIZ)
@app.post('/api/teacher/google-login')
def google_login():
 client_id=os.environ.get('GOOGLE_CLIENT_ID','').strip()
 allowed={email.strip().casefold() for email in os.environ.get('TEACHER_EMAIL','').split(',') if email.strip()}
 if not client_id or not allowed:
  return jsonify(error='Google teacher sign-in is not configured in Render.'),503
 credential=str((request.get_json(silent=True) or {}).get('credential',''))
 if not credential or len(credential)>8192:
  return jsonify(error='Missing or invalid Google sign-in credential.'),400
 try:
  payload=id_token.verify_oauth2_token(credential,google_requests.Request(),client_id)
  email=str(payload.get('email','')).strip().casefold()
  if payload.get('iss') not in ('accounts.google.com','https://accounts.google.com') or payload.get('email_verified') is not True or email not in allowed:
   return jsonify(error='This Google account is not authorized as a teacher.'),403
 except ValueError:
  return jsonify(error='Google authentication failed. Please sign in again.'),401
 session.clear()
 session['teacher']=True
 session['teacher_email']=email
 session.permanent=False
 return jsonify(ok=True)
@app.post('/api/teacher/logout')
def logout():session.clear();return jsonify(ok=True)
@app.get('/api/teacher/status')
def status():return jsonify(teacher=bool(session.get('teacher')),google_ready=bool(os.environ.get('GOOGLE_CLIENT_ID') and os.environ.get('TEACHER_EMAIL')))
@app.get('/api/teacher/data')
@auth
def data():return jsonify(students=[parse(r) for r in all_rows()],quiz_total=len(QUIZ),roles=ROLES)
@app.get('/api/teacher/export.csv')
@auth
def export():
 output=io.StringIO(); w=csv.writer(output); w.writerow(['Name','Role','Initial position','Final vote','Quiz score','Quiz attempted','Evidence 1','Evidence 2','Claim','Counterargument','Cross-examination question','Deliberation','Final verdict','Last updated'])
 for r in map(parse,all_rows()):
  a=r['answers'];w.writerow([r['display_name'],r['role'],r['stance'],r['vote'],r['score'],r['attempted'],a.get('evidence1',''),a.get('evidence2',''),a.get('claim',''),a.get('counter',''),a.get('question',''),a.get('deliberation',''),a.get('verdict',''),r['updated_at']])
 output.seek(0);return send_file(io.BytesIO(output.getvalue().encode('utf-8-sig')),mimetype='text/csv',as_attachment=True,download_name='Mr_Kelada_Courtroom_Results.csv')
@app.get('/api/qr')
def qr():
 url=request.url_root.rstrip('/')+'/student'
 img=qrcode.make(url);buf=io.BytesIO();img.save(buf,format='PNG');buf.seek(0)
 return send_file(buf,mimetype='image/png',max_age=60)
@app.get('/api/teacher/quiz-meta')
@auth
def quiz_meta():return jsonify(questions=QUIZ)
@app.get('/api/quiz')
def quiz():return jsonify(questions=[{'q':q['q'],'answers':q['answers']} for q in QUIZ])
@app.post('/api/student/join')
def join():
 obj=request.get_json(silent=True) or {};name=str(obj.get('name','')).strip()[:48];role=str(obj.get('role',''))
 if len(name)<2 or role not in ROLES:return jsonify(error='Enter a nickname of at least 2 characters and choose a role.'),400
 sid=secrets.token_urlsafe(18);now=datetime.now(timezone.utc).isoformat()
 with conn() as c:c.execute(sql('INSERT INTO students (id,display_name,role,stance,answers,quiz,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)'),(sid,name,role,'','{}','{}',now,now))
 return jsonify(id=sid,student={'name':name,'role':role})
@app.get('/api/student/<sid>')
def student(sid):
 r=get_row(sid)
 if not r:return jsonify(error='Student record not found'),404
 d=parse(r);return jsonify(name=d['display_name'],role=d['role'],stance=d['stance'],answers=d['answers'],quiz=d['quiz'],vote=d['vote'],score=d['score'],attempted=d['attempted'])
@app.post('/api/student/<sid>')
def update(sid):
 r=get_row(sid)
 if not r:return jsonify(error='Student record not found'),404
 obj=request.get_json(silent=True) or {};answer=json.loads(r['answers'] or '{}');quiz=json.loads(r['quiz'] or '{}');stance=r['stance'];vote=r.get('vote') or ''
 allowed={'evidence1','evidence2','interpretation1','interpretation2','claim','counter','response','question','deliberation','verdict','speaker_notes'}
 if 'answers' in obj:
  for k,v in obj['answers'].items():
   if k in allowed and isinstance(v,str):answer[k]=v[:5000]
 if 'stance' in obj and obj['stance'] in ['Unfair','Fair','Complicated']:stance=obj['stance']
 if obj.get('vote') in ['Guilty','Not guilty','Undecided']:
  vote=obj['vote']
 if 'quiz' in obj:
  for k,v in obj['quiz'].items():
   if k.isdigit() and int(k)<len(QUIZ) and isinstance(v,int) and 0<=v<4:quiz[k]=v
 now=datetime.now(timezone.utc).isoformat()
 with conn() as c:c.execute(sql('UPDATE students SET stance=?,answers=?,quiz=?,vote=?,updated_at=? WHERE id=?'),(stance,json.dumps(answer),json.dumps(quiz),vote,now,sid))
 d=parse(get_row(sid));return jsonify(ok=True,score=d['score'],attempted=d['attempted'],quiz_total=len(QUIZ))

if __name__=='__main__':app.run(debug=True,port=5000)