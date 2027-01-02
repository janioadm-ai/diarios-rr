# frases feitas dos diários (1998 a 2007, texto de hoje no site): dado o que vem antes ou depois, qual palavra costuma vir? só contextos muito repetidos
import sqlite3,sys,collections,pickle,re,numpy as np; sys.path.insert(0,'/home/claude/diarios-rr/scripts'); import releitura as R
ids={}; forma=collections.Counter(); T=[]
def ficha(w):
    k=R.chave(w); return "#" if re.fullmatch(r"[\dolis.,/-]*\d[\dolis.,/-]*",k or "x") else k
for a in range(1998,2008):
    c=sqlite3.connect(f'file:/home/claude/rel/novo-{a}.sqlite?mode=ro',uri=True); n=0
    for (t,) in c.execute("select texto from conteudo"):
        t=re.sub(r"(\w)-\n(\w)",r"\1\2",t or "")
        for w in t.split():
            k=ficha(w)
            if not k: continue
            T.append(ids.setdefault(k,len(ids)+1)); n+=1
            if k!="#": forma[(k,re.sub(r"^\W+|\W+$","",w))]+=1
        T.append(0)
    c.close(); print(a,n,len(ids),flush=True)
T=np.array(T,dtype=np.uint64); inv={v:k for k,v in ids.items()}; P=np.uint64(1000003)
def tabela(ctx,alvo):
    """ctx: 3 colunas, alvo: coluna. Devolve {(c1,c2,c3): (palavra, vezes, parte)} para contextos com 40 ou mais vezes"""
    h=((ctx[0]*P+ctx[1])*P+ctx[2]); ok=(ctx[0]>0)&(ctx[1]>0)&(ctx[2]>0)&(alvo>0); idx=np.nonzero(ok)[0]; h=h[idx]; ordem=np.argsort(h,kind="stable"); h=h[ordem]; idx=idx[ordem]
    ini=np.nonzero(np.r_[True,h[1:]!=h[:-1]])[0]; fim=np.r_[ini[1:],len(h)]; o={}
    for a,b in zip(ini[fim-ini>=40],fim[fim-ini>=40]):
        v,n=np.unique(alvo[idx[a:b]],return_counts=True); m=n.argmax(); parte=n[m]/(b-a)
        if parte>=.6: q=idx[a]; o[tuple(inv[int(c[q])] for c in ctx)]=(inv[int(v[m])],int(b-a),float(parte))
    return o
antes=tabela([T[:-3],T[1:-2],T[2:-1]],T[3:]); depois=tabela([T[1:-2],T[2:-1],T[3:]],T[:-3]); meio=tabela([T[:-3],T[1:-2],T[3:]],T[2:-1]); meio2=tabela([T[:-3],T[2:-1],T[3:]],T[1:-2])
melhor={}
for (k,f),n in forma.items():
    if n>melhor.get(k,("",0))[1]: melhor[k]=(f,n)
usadas={v[0] for d in(antes,depois,meio,meio2) for v in d.values()}
pickle.dump({"antes":antes,"depois":depois,"meio":meio,"meio2":meio2,"forma":{k:v[0] for k,v in melhor.items() if k in usadas}},open('/home/claude/leis/frases.pkl','wb')); print(len(T),"palavras;",len(antes),len(depois),len(meio),len(meio2),"contextos")
for c in (("senador","helio","campos"),("campos","boa","vista")): print(c,antes.get(c),depois.get(c))
