import os, json, hmac, hashlib, secrets, base64, time, uuid, csv, io, re, subprocess, tempfile
from datetime import datetime, date, timedelta, timezone
from typing import Optional
from fastapi import FastAPI, HTTPException, Header, Depends, UploadFile, File, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, Column, String, Integer, Float, Boolean, DateTime, Text, ForeignKey, Index
from sqlalchemy.orm import declarative_base, sessionmaker, Session

APP_SECRET=os.getenv('APP_SECRET','CHANGE_ME_BEFORE_DEPLOYMENT_'+secrets.token_hex(12))
DATABASE_URL=os.getenv('DATABASE_URL','sqlite:///./family_hisab_v3.db')
if DATABASE_URL.startswith('postgres://'): DATABASE_URL=DATABASE_URL.replace('postgres://','postgresql+psycopg://',1)
elif DATABASE_URL.startswith('postgresql://'): DATABASE_URL=DATABASE_URL.replace('postgresql://','postgresql+psycopg://',1)
engine=create_engine(DATABASE_URL,connect_args={'check_same_thread':False} if DATABASE_URL.startswith('sqlite') else {},pool_pre_ping=True)
DB=sessionmaker(bind=engine,autoflush=False,autocommit=False); Base=declarative_base()
def uid(): return str(uuid.uuid4())
def hash_pin(pin,salt=None):
    salt=salt or secrets.token_hex(16); return salt+'$'+hashlib.scrypt(pin.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1).hex()
def verify_pin(pin,stored):
    try:
        salt,digest=stored.split('$',1); return hmac.compare_digest(hashlib.scrypt(pin.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1).hex(),digest)
    except Exception: return False
def token_for(uid_):
    payload=base64.urlsafe_b64encode(json.dumps({'sub':uid_,'exp':int(time.time())+86400}).encode()).decode().rstrip('=')
    sig=hmac.new(APP_SECRET.encode(),payload.encode(),hashlib.sha256).hexdigest(); return payload+'.'+sig
def token_user(tok):
    try:
        body,sig=tok.split('.',1); good=hmac.new(APP_SECRET.encode(),body.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig,good): raise ValueError()
        data=json.loads(base64.urlsafe_b64decode(body+'='*(-len(body)%4)))
        if data['exp']<time.time(): raise ValueError()
        return data['sub']
    except Exception: raise HTTPException(401,'Session expired. Login again.')

class User(Base):
    __tablename__='users'; id=Column(String,primary_key=True,default=uid); name=Column(String,nullable=False); phone=Column(String,unique=True,nullable=False,index=True); pin_hash=Column(String,nullable=False); photo=Column(Text,default=''); voice=Column(Text,default='{}'); created_at=Column(DateTime,default=datetime.utcnow)
class Family(Base):
    __tablename__='families'; id=Column(String,primary_key=True,default=uid); name=Column(String,nullable=False); invite=Column(String,unique=True,nullable=False,index=True); creator_id=Column(String,nullable=False); created_at=Column(DateTime,default=datetime.utcnow)
class Membership(Base):
    __tablename__='memberships'; id=Column(String,primary_key=True,default=uid); family_id=Column(String,ForeignKey('families.id'),index=True); user_id=Column(String,ForeignKey('users.id'),index=True); role=Column(String,default='member'); status=Column(String,default='pending'); joined_at=Column(DateTime,default=datetime.utcnow)
class Entry(Base):
    __tablename__='entries'; id=Column(String,primary_key=True,default=uid); family_id=Column(String,index=True); user_id=Column(String,index=True); kind=Column(String,nullable=False); amount=Column(Float,nullable=False); description=Column(String,nullable=False); category=Column(String,default='Other'); entry_date=Column(String,index=True); entry_time=Column(String,default=''); method=Column(String,default='manual'); created_at=Column(DateTime,default=datetime.utcnow); updated_at=Column(DateTime,default=datetime.utcnow)
class Extra(Base):
    __tablename__='extras'; id=Column(String,primary_key=True,default=uid); family_id=Column(String,index=True); user_id=Column(String,index=True); kind=Column(String,index=True); title=Column(String,nullable=False); amount=Column(Float,default=0); due_date=Column(String,default=''); data=Column(Text,default='{}'); created_at=Column(DateTime,default=datetime.utcnow); updated_at=Column(DateTime,default=datetime.utcnow)
class Audit(Base):
    __tablename__='audit_logs'; id=Column(String,primary_key=True,default=uid); family_id=Column(String,index=True); actor_id=Column(String); action=Column(String); entity=Column(String); entity_id=Column(String); details=Column(Text,default='{}'); created_at=Column(DateTime,default=datetime.utcnow,index=True)
class PushSub(Base):
    __tablename__='push_subscriptions'; id=Column(String,primary_key=True,default=uid); user_id=Column(String,index=True); endpoint=Column(Text,unique=True); subscription=Column(Text); created_at=Column(DateTime,default=datetime.utcnow)
class NotificationLog(Base):
    __tablename__='notification_logs'; id=Column(String,primary_key=True,default=uid); user_id=Column(String,index=True); month=Column(String); sent_at=Column(DateTime,default=datetime.utcnow)
Base.metadata.create_all(engine)
app=FastAPI(title='Family Hisab V3 API',version='3.0.0')
origins=os.getenv('FRONTEND_ORIGIN','*').split(','); app.add_middleware(CORSMiddleware,allow_origins=origins,allow_credentials=True,allow_methods=['*'],allow_headers=['*'])
def db():
    s=DB()
    try: yield s
    finally: s.close()
def current(authorization:Optional[str]=Header(None),s:Session=Depends(db)):
    if not authorization or not authorization.startswith('Bearer '): raise HTTPException(401,'Login required')
    u=s.get(User,token_user(authorization[7:]))
    if not u: raise HTTPException(401,'Account not found')
    return u
def family_for(s,u):
    m=s.query(Membership).filter_by(user_id=u.id,status='active').order_by(Membership.joined_at).first()
    if not m: raise HTTPException(404,'No active family. Create or join one.')
    f=s.get(Family,m.family_id); return f,m
def require_member(s,f,u):
    m=s.query(Membership).filter_by(family_id=f.id,user_id=u.id,status='active').first()
    if not m: raise HTTPException(403,'Not an active member')
    return m
def require_creator(f,u):
    if f.creator_id!=u.id: raise HTTPException(403,'Only Family Creator can do this')
def audit(s,f,u,action,entity,eid='',details=None):
    s.add(Audit(family_id=f.id,actor_id=u.id,action=action,entity=entity,entity_id=eid,details=json.dumps(details or {},ensure_ascii=False)))
def safe_user(s,uid_):
    u=s.get(User,uid_); return {'id':u.id,'name':u.name,'phone':u.phone} if u else {'id':uid_,'name':'Former member'}

class Register(BaseModel): name:str; phone:str; pin:str=Field(min_length=4,max_length=12)
class Login(BaseModel): phone:str; pin:str
class FamilyIn(BaseModel): name:str
class JoinIn(BaseModel): invite:str
class EntryIn(BaseModel): kind:str; amount:float=Field(gt=0); description:str=Field(min_length=1,max_length=250); category:str='Other'; entry_date:str; entry_time:str=''; method:str='manual'
class ExtraIn(BaseModel): kind:str; title:str; amount:float=0; due_date:str=''; data:dict={}
class VoiceIn(BaseModel): language:str='gu-IN'; gender:str='default'; rate:float=Field(default=1,ge=.5,le=2); volume:float=Field(default=1,ge=0,le=1)
class TransferIn(BaseModel): user_id:str
class ImportIn(BaseModel): entries:list[dict]=[]; extras:list[dict]=[]
class PushIn(BaseModel): subscription:dict
class AIIn(BaseModel): question:str=Field(min_length=2,max_length=1000)

@app.get('/')
def home(): return {'name':'Family Hisab V3','status':'ok','version':'3.0.0'}
@app.get('/config')
def config(): return {'vapid_public_key':os.getenv('VAPID_PUBLIC_KEY',''),'ai_enabled':bool(os.getenv('OPENAI_API_KEY')),'ocr_enabled':True,'auto_lock_minutes':10}
@app.post('/auth/register')
def register(x:Register,s:Session=Depends(db)):
    if not x.phone.isdigit() or len(x.phone)<10: raise HTTPException(400,'Enter valid mobile number')
    if s.query(User).filter_by(phone=x.phone).first(): raise HTTPException(409,'This phone already has an account')
    u=User(name=x.name.strip(),phone=x.phone,pin_hash=hash_pin(x.pin)); s.add(u); s.commit(); return {'token':token_for(u.id),'user':safe_user(s,u.id)}
@app.post('/auth/login')
def login(x:Login,s:Session=Depends(db)):
    u=s.query(User).filter_by(phone=x.phone).first()
    if not u or not verify_pin(x.pin,u.pin_hash): raise HTTPException(401,'Wrong phone number or PIN')
    return {'token':token_for(u.id),'user':safe_user(s,u.id)}
@app.get('/me')
def me(u:User=Depends(current)): return {'id':u.id,'name':u.name,'phone':u.phone,'voice':json.loads(u.voice or '{}')}
@app.put('/settings/voice')
def voice_set(x:VoiceIn,u:User=Depends(current),s:Session=Depends(db)):
    u.voice=x.model_dump_json(); s.commit(); return {'ok':True}
@app.post('/families')
def family_create(x:FamilyIn,u:User=Depends(current),s:Session=Depends(db)):
    code=secrets.token_urlsafe(7).upper()[:9]; f=Family(name=x.name.strip(),invite=code,creator_id=u.id); s.add(f); s.flush(); s.add(Membership(family_id=f.id,user_id=u.id,role='creator',status='active')); audit(s,f,u,'create','family',f.id); s.commit(); return {'id':f.id,'name':f.name,'invite':code}
@app.post('/families/join')
def family_join(x:JoinIn,u:User=Depends(current),s:Session=Depends(db)):
    f=s.query(Family).filter_by(invite=x.invite.strip().upper()).first()
    if not f: raise HTTPException(404,'Invalid invite code')
    old=s.query(Membership).filter_by(family_id=f.id,user_id=u.id).first()
    if old: return {'status':old.status}
    m=Membership(family_id=f.id,user_id=u.id,status='pending'); s.add(m); audit(s,f,u,'request_join','membership',m.id); s.commit(); return {'status':'pending'}
@app.get('/families/mine')
def family_mine(u:User=Depends(current),s:Session=Depends(db)):
    f,m=family_for(s,u); ms=s.query(Membership).filter_by(family_id=f.id,status='active').all(); pend=s.query(Membership).filter_by(family_id=f.id,status='pending').all() if f.creator_id==u.id else []
    return {'id':f.id,'name':f.name,'invite':f.invite if f.creator_id==u.id else None,'creator_id':f.creator_id,'is_creator':f.creator_id==u.id,'members':[{'id':z.user_id,'name':safe_user(s,z.user_id)['name'],'role':z.role,'joined_at':z.joined_at.isoformat()} for z in ms],'pending':[{'id':z.user_id,**safe_user(s,z.user_id),'requested_at':z.joined_at.isoformat()} for z in pend]}
@app.post('/families/requests/{user_id}/{decision}')
def family_decide(user_id:str,decision:str,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); require_creator(f,u)
    if decision not in ('approve','reject'): raise HTTPException(400,'Invalid decision')
    m=s.query(Membership).filter_by(family_id=f.id,user_id=user_id,status='pending').first()
    if not m: raise HTTPException(404,'Request not found')
    if decision=='approve': m.status='active'; audit(s,f,u,'approve_member','membership',m.id,{'member':user_id})
    else: s.delete(m); audit(s,f,u,'reject_member','membership',m.id,{'member':user_id})
    s.commit(); return {'ok':True}
@app.delete('/families/members/{user_id}')
def family_kick(user_id:str,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); require_creator(f,u)
    if user_id==u.id: raise HTTPException(400,'Transfer creator role before leaving')
    m=s.query(Membership).filter_by(family_id=f.id,user_id=user_id,status='active').first()
    if not m: raise HTTPException(404,'Member not found')
    m.status='kicked'; audit(s,f,u,'kick_member','membership',m.id,{'member':user_id,'history_preserved':True}); s.commit(); return {'ok':True,'history_preserved':True}
@app.post('/families/transfer')
def family_transfer(x:TransferIn,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); require_creator(f,u); target=s.query(Membership).filter_by(family_id=f.id,user_id=x.user_id,status='active').first()
    if not target: raise HTTPException(404,'Active member not found')
    old=s.query(Membership).filter_by(family_id=f.id,user_id=u.id,status='active').first(); old.role='member'; target.role='creator'; f.creator_id=x.user_id; audit(s,f,u,'transfer_creator','family',f.id,{'new_creator':x.user_id}); s.commit(); return {'ok':True}
@app.post('/families/leave')
def family_leave(u:User=Depends(current),s:Session=Depends(db)):
    f,m=family_for(s,u)
    if f.creator_id==u.id:
        nxt=s.query(Membership).filter(Membership.family_id==f.id,Membership.status=='active',Membership.user_id!=u.id).order_by(Membership.joined_at).first()
        if not nxt: raise HTTPException(400,'Add a member or transfer creator before leaving')
        f.creator_id=nxt.user_id; nxt.role='creator'
    m.status='left'; audit(s,f,u,'leave_family','membership',m.id,{'history_preserved':True}); s.commit(); return {'ok':True,'history_preserved':True}

@app.post('/entries')
def entry_add(x:EntryIn,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u)
    if x.kind not in ('income','expense'): raise HTTPException(400,'Invalid transaction type')
    e=Entry(family_id=f.id,user_id=u.id,**x.model_dump()); s.add(e); s.flush(); audit(s,f,u,'create','entry',e.id,x.model_dump()); s.commit(); return {'id':e.id,'ok':True}
@app.get('/entries')
def entry_list(scope:str='personal',start:str='',end:str='',u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); q=s.query(Entry).filter_by(family_id=f.id)
    if scope=='personal': q=q.filter_by(user_id=u.id)
    if start:q=q.filter(Entry.entry_date>=start)
    if end:q=q.filter(Entry.entry_date<=end)
    out=[]
    for e in q.order_by(Entry.entry_date.desc(),Entry.entry_time.desc()).limit(5000):
        out.append({'id':e.id,'kind':e.kind,'amount':e.amount,'description':e.description,'category':e.category,'entry_date':e.entry_date,'entry_time':e.entry_time,'method':e.method,'user_id':e.user_id,'author':safe_user(s,e.user_id)['name'],'can_edit':e.user_id==u.id})
    return out
@app.put('/entries/{eid}')
def entry_edit(eid:str,x:EntryIn,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); e=s.query(Entry).filter_by(id=eid,family_id=f.id).first()
    if not e: raise HTTPException(404,'Entry not found')
    if e.user_id!=u.id: raise HTTPException(403,'Only the author can edit this entry')
    before={'kind':e.kind,'amount':e.amount,'description':e.description,'category':e.category,'entry_date':e.entry_date}
    for k,v in x.model_dump().items(): setattr(e,k,v)
    e.updated_at=datetime.utcnow(); audit(s,f,u,'update','entry',eid,{'before':before,'after':x.model_dump()}); s.commit(); return {'ok':True}
@app.delete('/entries/{eid}')
def entry_delete(eid:str,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); e=s.query(Entry).filter_by(id=eid,family_id=f.id).first()
    if not e: raise HTTPException(404,'Entry not found')
    if e.user_id!=u.id: raise HTTPException(403,'Only the author can delete this entry')
    snapshot={'kind':e.kind,'amount':e.amount,'description':e.description,'date':e.entry_date}; audit(s,f,u,'delete','entry',eid,snapshot); s.delete(e); s.commit(); return {'ok':True}
@app.get('/dashboard')
def dashboard(u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); rows=s.query(Entry).filter_by(family_id=f.id).all()
    def sums(rs):
        inc=sum(x.amount for x in rs if x.kind=='income'); exp=sum(x.amount for x in rs if x.kind=='expense'); return {'income':inc,'expense':exp,'balance':inc-exp}
    active=s.query(Membership).filter_by(family_id=f.id,status='active').all(); per=[]
    for m in active:
        own=[x for x in rows if x.user_id==m.user_id]; per.append({'user_id':m.user_id,'name':safe_user(s,m.user_id)['name'],**sums(own)})
    cats={}
    for e in rows:
        if e.kind=='expense': cats[e.category]=cats.get(e.category,0)+e.amount
    months=[]
    for offset in range(5,-1,-1):
        first=date.today().replace(day=1)
        idx=first.year*12+first.month-1-offset; yy=idx//12; mm=idx%12+1; key=f'{yy:04d}-{mm:02d}'
        mr=[e for e in rows if e.entry_date.startswith(key)]
        months.append({'month':key,'income':sum(e.amount for e in mr if e.kind=='income'),'expense':sum(e.amount for e in mr if e.kind=='expense')})
    return {'family':sums(rows),'personal':sums([x for x in rows if x.user_id==u.id]),'members':per,'categories':cats,'months':months}

# General personal modules: budget, goal, loan, recurring, bill. CRUD is owner-only.
@app.post('/extras')
def extra_add(x:ExtraIn,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u)
    if x.kind not in ('budget','goal','loan','recurring','bill'): raise HTTPException(400,'Invalid module')
    z=Extra(family_id=f.id,user_id=u.id,kind=x.kind,title=x.title,amount=x.amount,due_date=x.due_date,data=json.dumps(x.data,ensure_ascii=False)); s.add(z); s.flush(); audit(s,f,u,'create',x.kind,z.id,x.model_dump()); s.commit(); return {'id':z.id,'ok':True}
@app.get('/extras')
def extra_list(kind:str='',u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); q=s.query(Extra).filter_by(family_id=f.id,user_id=u.id)
    if kind:q=q.filter_by(kind=kind)
    return [{'id':z.id,'kind':z.kind,'title':z.title,'amount':z.amount,'due_date':z.due_date,'data':json.loads(z.data or '{}')} for z in q.order_by(Extra.created_at.desc()).all()]
@app.put('/extras/{eid}')
def extra_edit(eid:str,x:ExtraIn,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); z=s.query(Extra).filter_by(id=eid,family_id=f.id,user_id=u.id).first()
    if not z: raise HTTPException(404,'Item not found')
    before={'title':z.title,'amount':z.amount,'due_date':z.due_date}; z.kind=x.kind; z.title=x.title; z.amount=x.amount; z.due_date=x.due_date; z.data=json.dumps(x.data,ensure_ascii=False); z.updated_at=datetime.utcnow(); audit(s,f,u,'update',x.kind,eid,{'before':before,'after':x.model_dump()}); s.commit(); return {'ok':True}
@app.delete('/extras/{eid}')
def extra_delete(eid:str,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); z=s.query(Extra).filter_by(id=eid,family_id=f.id,user_id=u.id).first()
    if not z: raise HTTPException(404,'Item not found')
    audit(s,f,u,'delete',z.kind,eid,{'title':z.title,'amount':z.amount}); s.delete(z); s.commit(); return {'ok':True}

@app.get('/reports/summary')
def report_summary(period:str='monthly',u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); today=date.today(); rows=s.query(Entry).filter_by(family_id=f.id).all()
    if period=='daily': key=today.isoformat(); rows=[e for e in rows if e.entry_date==key]
    elif period=='monthly': key=today.strftime('%Y-%m'); rows=[e for e in rows if e.entry_date.startswith(key)]
    elif period=='yearly': key=str(today.year); rows=[e for e in rows if e.entry_date.startswith(key)]
    elif period=='weekly': key='last 7 days'; cutoff=(today-timedelta(days=6)).isoformat(); rows=[e for e in rows if e.entry_date>=cutoff]
    else: raise HTTPException(400,'Use daily, weekly, monthly, yearly')
    inc=sum(e.amount for e in rows if e.kind=='income'); exp=sum(e.amount for e in rows if e.kind=='expense')
    cats={}
    for e in rows:
        if e.kind=='expense': cats[e.category]=cats.get(e.category,0)+e.amount
    return {'period':period,'label':key,'income':inc,'expense':exp,'savings':inc-exp,'count':len(rows),'categories':cats}
@app.get('/reports/export/{fmt}')
def report_export(fmt:str,scope:str='personal',u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); q=s.query(Entry).filter_by(family_id=f.id)
    if scope!='family': q=q.filter_by(user_id=u.id)
    rows=q.order_by(Entry.entry_date,Entry.entry_time).all(); data=[{'Date':e.entry_date,'Time':e.entry_time,'Type':e.kind,'Amount':e.amount,'Description':e.description,'Category':e.category,'Member':safe_user(s,e.user_id)['name'],'Method':e.method} for e in rows]
    if fmt=='csv':
        out=io.StringIO(); w=csv.DictWriter(out,fieldnames=list(data[0].keys()) if data else ['Date','Time','Type','Amount','Description','Category','Member','Method']); w.writeheader(); w.writerows(data); b=io.BytesIO(out.getvalue().encode('utf-8-sig')); return StreamingResponse(b,media_type='text/csv',headers={'Content-Disposition':'attachment; filename=family-hisab-report.csv'})
    if fmt=='xlsx':
        try: from openpyxl import Workbook
        except ImportError: raise HTTPException(501,'Install openpyxl')
        wb=Workbook(); ws=wb.active; ws.title='Hisab'; headers=list(data[0].keys()) if data else ['Date','Time','Type','Amount','Description','Category','Member','Method']; ws.append(headers)
        for row in data: ws.append([row.get(k,'') for k in headers])
        buf=io.BytesIO(); wb.save(buf); buf.seek(0); return StreamingResponse(buf,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename=family-hisab-report.xlsx'})
    if fmt=='pdf':
        try:
            from reportlab.lib.pagesizes import A4,landscape
            from reportlab.platypus import SimpleDocTemplate,Table,TableStyle,Paragraph,Spacer
            from reportlab.lib import colors
            from reportlab.lib.styles import getSampleStyleSheet
        except ImportError: raise HTTPException(501,'Install reportlab')
        buf=io.BytesIO(); doc=SimpleDocTemplate(buf,pagesize=landscape(A4)); styles=getSampleStyleSheet(); story=[Paragraph('Family Hisab Report',styles['Title']),Spacer(1,12)]
        headers=list(data[0].keys()) if data else ['Date','Time','Type','Amount','Description','Category','Member','Method']; table=Table([headers]+[[str(r.get(k,''))[:55] for k in headers] for r in data],repeatRows=1)
        table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#28356f')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('GRID',(0,0),(-1,-1),.3,colors.grey),('FONTSIZE',(0,0),(-1,-1),7),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#edf0fa')])]))
        story.append(table); doc.build(story); buf.seek(0); return StreamingResponse(buf,media_type='application/pdf',headers={'Content-Disposition':'attachment; filename=family-hisab-report.pdf'})
    raise HTTPException(400,'Format must be csv, xlsx or pdf')
@app.get('/backup/export')
def backup_export(u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); require_creator(f,u)
    entries=s.query(Entry).filter_by(family_id=f.id).all()
    extras=s.query(Extra).filter_by(family_id=f.id).all()
    memberships=s.query(Membership).filter_by(family_id=f.id).all()
    payload={'version':3,'family':{'id':f.id,'name':f.name,'invite':f.invite},
      'members':[{'user_id':m.user_id,'role':m.role,'status':m.status,'joined_at':m.joined_at.isoformat()} for m in memberships],
      'entries':[{'id':e.id,'user_id':e.user_id,'kind':e.kind,'amount':e.amount,'description':e.description,'category':e.category,'entry_date':e.entry_date,'entry_time':e.entry_time,'method':e.method} for e in entries],
      'extras':[{'id':z.id,'user_id':z.user_id,'kind':z.kind,'title':z.title,'amount':z.amount,'due_date':z.due_date,'data':json.loads(z.data or '{}')} for z in extras]}
    audit(s,f,u,'export','backup',f.id,{'entries':len(entries),'extras':len(extras)}); s.commit(); return payload
@app.post('/backup/import-merge')
def backup_import(x:ImportIn,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); require_creator(f,u)
    existing={e.id for e in s.query(Entry).filter_by(family_id=f.id).all()}; active={m.user_id for m in s.query(Membership).filter_by(family_id=f.id,status='active').all()}; added=0; skipped=0
    for row in x.entries:
        try:
            if not row.get('id') or row['id'] in existing or row.get('user_id') not in active: skipped+=1; continue
            if row.get('kind') not in ('income','expense') or float(row['amount'])<=0: skipped+=1; continue
            e=Entry(id=row['id'],family_id=f.id,user_id=row['user_id'],kind=row['kind'],amount=float(row['amount']),description=str(row['description'])[:250],category=str(row.get('category','Other'))[:80],entry_date=str(row['entry_date']),entry_time=str(row.get('entry_time','')),method=str(row.get('method','backup')))
            s.add(e); existing.add(e.id); added+=1
        except (KeyError,ValueError,TypeError): skipped+=1
    existing_extras={z.id for z in s.query(Extra).filter_by(family_id=f.id).all()}; extras_added=0
    for row in x.extras:
        try:
            if not row.get('id') or row['id'] in existing_extras or row.get('user_id') not in active: skipped+=1; continue
            if row.get('kind') not in ('budget','goal','loan','recurring','bill'): skipped+=1; continue
            s.add(Extra(id=row['id'],family_id=f.id,user_id=row['user_id'],kind=row['kind'],title=str(row['title'])[:180],amount=float(row.get('amount',0)),due_date=str(row.get('due_date','')),data=json.dumps(row.get('data',{}),ensure_ascii=False))); existing_extras.add(row['id']); extras_added+=1
        except (KeyError,ValueError,TypeError): skipped+=1
    audit(s,f,u,'import_merge','backup',f.id,{'added':added,'skipped':skipped,'extras_added':extras_added}); s.commit(); return {'added':added,'duplicates_skipped':skipped,'extras_added':extras_added}

@app.get('/audit')
def audit_list(limit:int=200,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); rows=s.query(Audit).filter_by(family_id=f.id).order_by(Audit.created_at.desc()).limit(min(limit,1000)).all()
    return [{'id':a.id,'actor':safe_user(s,a.actor_id)['name'],'action':a.action,'entity':a.entity,'entity_id':a.entity_id,'details':json.loads(a.details or '{}'),'created_at':a.created_at.isoformat()} for a in rows]

@app.post('/push/subscribe')
def push_sub(x:PushIn,u:User=Depends(current),s:Session=Depends(db)):
    ep=x.subscription.get('endpoint')
    if not ep: raise HTTPException(400,'Invalid subscription')
    z=s.query(PushSub).filter_by(endpoint=ep).first()
    if not z: s.add(PushSub(user_id=u.id,endpoint=ep,subscription=json.dumps(x.subscription)))
    else: z.user_id=u.id; z.subscription=json.dumps(x.subscription)
    s.commit(); return {'ok':True}
@app.post('/push/monthly-send')
def push_monthly_send(authorization:Optional[str]=Header(None),s:Session=Depends(db)):
    # Invoke from a trusted scheduler at 20:00 on each month's final day.
    if not os.getenv('CRON_SECRET') or authorization!='Bearer '+os.getenv('CRON_SECRET'): raise HTTPException(403,'Forbidden')
    today=date.today(); tomorrow=today+timedelta(days=1)
    if tomorrow.month==today.month: return {'sent':0,'reason':'Not month end'}
    month=today.strftime('%Y-%m'); sent=0
    try: from pywebpush import webpush,WebPushException
    except ImportError: raise HTTPException(501,'Install pywebpush')
    for sub in s.query(PushSub).all():
        if s.query(NotificationLog).filter_by(user_id=sub.user_id,month=month).first(): continue
        try:
            webpush(subscription_info=json.loads(sub.subscription),data=json.dumps({'title':'Family Hisab','body':'આજે તમારો હિસાબનો દિવસ છે! આ મહિનાનો સંપૂર્ણ હિસાબ જોવા માટે Family Hisab ખોલો.','url':'/'}),vapid_private_key=os.getenv('VAPID_PRIVATE_KEY'),vapid_claims={'sub':os.getenv('VAPID_SUBJECT','mailto:admin@example.com')})
            s.add(NotificationLog(user_id=sub.user_id,month=month)); sent+=1
        except Exception: continue
    s.commit(); return {'sent':sent,'month':month}
@app.post('/ocr/receipt')
async def receipt_ocr(file:UploadFile=File(...),u:User=Depends(current)):
    if file.content_type not in ('image/jpeg','image/png','image/webp'): raise HTTPException(415,'Upload JPG, PNG or WEBP image')
    raw=await file.read()
    if len(raw)>8*1024*1024: raise HTTPException(413,'Image must be under 8 MB')
    try:
        with tempfile.NamedTemporaryFile(suffix='.img') as f:
            f.write(raw); f.flush(); proc=subprocess.run(['tesseract',f.name,'stdout','-l',os.getenv('TESSERACT_LANG','eng')],capture_output=True,text=True,timeout=20)
        text=proc.stdout.strip()
        if proc.returncode!=0: raise RuntimeError(proc.stderr[:200])
    except FileNotFoundError: raise HTTPException(501,'Install Tesseract OCR on server and set TESSERACT_LANG (e.g. eng+guj)')
    except Exception as e: raise HTTPException(500,'OCR failed: '+str(e))
    amounts=re.findall(r'(?<!\d)(\d{1,7}(?:[.,]\d{1,2})?)(?!\d)',text)
    return {'text':text,'possible_amounts':amounts[-10:],'note':'OCR suggestions only. Verify amount and details before saving.'}
@app.post('/ai/insights')
def ai_insights(x:AIIn,u:User=Depends(current),s:Session=Depends(db)):
    f,_=family_for(s,u); rows=s.query(Entry).filter_by(family_id=f.id).order_by(Entry.entry_date.desc()).limit(500).all()
    summary={'income':sum(e.amount for e in rows if e.kind=='income'),'expense':sum(e.amount for e in rows if e.kind=='expense'),'categories':{}}
    for e in rows:
        if e.kind=='expense': summary['categories'][e.category]=summary['categories'].get(e.category,0)+e.amount
    key=os.getenv('OPENAI_API_KEY')
    if not key:
        largest=sorted(summary['categories'].items(),key=lambda z:z[1],reverse=True)[:3]
        return {'mode':'local_insights','answer':f"આપેલા તાજેતરના recordsમાં આવક ₹{summary['income']:.2f}, ખર્ચ ₹{summary['expense']:.2f}, બચત ₹{summary['income']-summary['expense']:.2f} છે. વધુ ખર્ચની categories: {', '.join(k+' ₹'+str(round(v,2)) for k,v in largest) or 'હજુ data નથી'}. AI provider જોડવા OPENAI_API_KEY set કરો."}
    # OpenAI-compatible Chat Completions API; only aggregate/category data is sent, never transaction descriptions.
    import urllib.request
    payload={'model':os.getenv('OPENAI_MODEL','gpt-4o-mini'),'messages':[{'role':'system','content':'You are a careful Gujarati-English family budgeting assistant. Give practical non-professional budgeting insights. Do not claim to be a financial advisor.'},{'role':'user','content':json.dumps({'question':x.question,'aggregates':summary},ensure_ascii=False)}],'temperature':0.3}
    req=urllib.request.Request('https://api.openai.com/v1/chat/completions',data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=25) as r: data=json.loads(r.read())
        answer=data['choices'][0]['message']['content']; return {'mode':'ai','answer':answer}
    except Exception as e: raise HTTPException(502,'AI provider request failed: '+str(e)[:180])

@app.get('/health')
def health(): return {'ok':True,'db':'connected'}
