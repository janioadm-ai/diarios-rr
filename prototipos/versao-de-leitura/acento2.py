import pickle,collections,sys; sys.path.insert(0,'/home/claude/diarios-rr/scripts'); import releitura as R
U,L=pickle.load(open('/home/claude/leis/acentos.pkl','rb')); o=[]
for T in(U,L):
    g=collections.defaultdict(list)
    for w,n in T.items(): g[R.sem_acento(w)].append((n,w))
    o.append({k:max(v)[1] for k,v in g.items() if sum(n for n,_ in v)>=50 and max(v)[0]>=.97*sum(n for n,_ in v)})
pickle.dump(tuple(o),open('/home/claude/leis/grafia.pkl','wb')); print(len(o[0]),len(o[1]),o[1].get('altera'),o[1].get('providencias'),o[1].get('esta'),o[0].get('ESTA'.lower()))
