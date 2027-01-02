# junta três leitores de IA, o Tesseract, o PP-OCR e o texto antigo: alinha as leituras da IA entre si, põe as rápidas pela posição,
# escolhe cada palavra por votação e marca as duvidosas
import sys,re,collections; sys.path[:0]=['/home/claude/leis','/home/claude/diarios-rr/scripts']
import releitura as R, ia
from montagem import blocos, texto, FAM, por_lugar
X,Y,LA,AL,CONF,TXT=R.X,R.Y,R.LA,R.AL,R.CONF,R.TXT
PESO={"L2":1.0,"L3":.9,"GLM":.85,"T":.5,"P":.55,"antiga":.2}; GRAF={"L2":1.0,"L3":1.0,"GLM":.6,"T":.5,"P":.25,"antiga":.15}
BONUS=1.1
def K(t):
    """Chave para comparar: "1º", "1°" e "1" são o mesmo número, e "R$" às vezes sai "RS"."""
    k=R.chave(t)
    if re.fullmatch(r"r[$s538]",k): return "r$"
    return re.sub(r"(?<=\d)[ºªo°]$","",k) if k[:1].isdigit() else k
def fichas(bl):
    """Palavras da leitura, na ordem, com o lugar de cada uma no bloco: [(texto, chave, bloco, célula)]."""
    return [(w,K(w),b,c) for b,(_,cs) in enumerate(bl) for c,cel in enumerate(cs) for w in cel]
def casar(A,B):
    """Para cada palavra de A, o pedaço de B que fica no lugar dela: {i: (j0, j1)}. Trechos diferentes do mesmo tamanho casam um a um."""
    ka,kb=[a[1] for a in A],[b[1] for b in B]; ia_=[i for i,k in enumerate(ka) if k]; ib=[j for j,k in enumerate(kb) if k]
    if not ia_ or not ib: return {},[]
    pares=ia.alinhar([ka[i] for i in ia_],[kb[j] for j in ib]); m={}; livres=[]; i=j=0
    for i0,i1,j0,j1 in pares+[(len(ia_),len(ia_),len(ib),len(ib))]:
        na,nb=i0-i,j0-j
        if na and na==nb:
            for k in range(na): m[ia_[i+k]]=(j+k,j+k+1)
        elif na or nb: livres.append((i,i0,j,j0))
        for x in range(i0,i1): m[ia_[x]]=(j0,j1) if i1-i0==1 else (j0,j1)
        i,j=i1,j1
    return {k:(ib[a],ib[b-1]+1) for k,(a,b) in m.items()},[(a,b,[ib[q] for q in range(c,d)]) for a,b,c,d in livres],
_gr=None
def grafia(t):
    """Acento: a forma que os diários digitais usam em 97% das vezes ou mais ("Alterá" -> "Altera", "orgãos" -> "órgãos")."""
    global _gr
    if _gr is None:
        import pickle; _gr=pickle.load(open('/home/claude/leis/grafia.pkl','rb'))
    def troca(m):
        w=m[0]; k=R.sem_acento(w); c=_gr[0].get(k) if w.isupper() else _gr[1].get(k)
        if not c or c==w or c==w.lower(): return w
        return c if w.isupper() or w.islower() else c[:1].upper()+c[1:] if w[:1].isupper() and w[1:].islower() else w
    return re.sub(r"(?<![\w@/.-])[^\W\d_]{4,}(?![\w@/]|[.-]\w)",troca,t)
_comuns=None
def quase(t):
    """Palavra que não existe e fica a uma letra de uma palavra muito comum ("RECRETA", "DECRETA"): é mais provável erro de leitura que nome."""
    global _comuns
    if _comuns is None:
        import pickle; _comuns=pickle.load(open('/home/claude/leis/comuns.pkl','rb'))
    k=re.sub(r"[^a-z]","",K(t))
    if len(k)<5: return False
    for i in range(len(k)):
        if k[:i]+k[i+1:] in _comuns: return True
        for c in "abcdefghijlmnopqrstuvxz":
            if k[:i]+c+k[i+1:] in _comuns or k[:i]+c+k[i:] in _comuns: return True
    return False
_fr=None
def frases_feitas(fora):
    """Frase que se repete nos diários ("Palácio Senador Hélio Campos"): confirma a palavra lida ou troca a que saiu errada, se as vizinhas não deixam dúvida."""
    global _fr
    if _fr is None:
        import pickle; _fr=pickle.load(open('/home/claude/leis/frases.pkl','rb'))
    cel=[(c,x) for _,cs in fora for c in cs for x in range(len(c)) if K(c[x][0])]; k=["#" if re.fullmatch(r"[\dolis.,/-]*\d[\dolis.,/-]*",K(c[x][0])) else K(c[x][0]) for c,x in cel]
    for i,(c,x) in enumerate(cel):
        t,d,alt=c[x][:3]
        if not(d or k[i]!="#" and R.nota(t)!=1): continue
        pr=[]
        for nome,idx in (("antes",(-3,-2,-1)),("depois",(1,2,3)),("meio",(-2,-1,1)),("meio2",(-1,1,2))):
            if all(0<=i+j<len(k) for j in idx):
                r=_fr[nome].get(tuple(k[i+j] for j in idx))
                if r and r[2]>=.9: pr.append(r)
        if not pr: continue
        votos=collections.Counter(r[0] for r in pr); q,nq=votos.most_common(1)[0]
        if len(votos)>1 or q=="#" or k[i]=="#" and nq<2: continue
        if q==k[i]: c[x]=(t,False,alt,*c[x][3:]); continue
        perto=max([ia.parecida(q,a) for a in [k[i],*alt]] or [0]); certo=nq>1 and min(r[2] for r in pr)>=.95
        if perto>=.5 or certo:
            f=_fr["forma"].get(q,q); m=re.match(r"^(\W*)(.*?)(\W*)$",t); nu=m[2]; f=f.upper() if nu.isupper() and len(nu)>1 else f.lower() if nu.islower() else f[:1].upper()+f[1:].lower() if nu[:1].isupper() and nu[1:].islower() else f
            c[x]=(m[1]+f+m[3],not(certo and perto>=.5),alt,*c[x][3:]); k[i]=q
def conserta(t):
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+[.,]\d{2}[.,;)]?",t):   # "34,000.00" ou "34.000.00" -> "34.000,00"
        fim=t[-1] if not t[-1].isdigit() else ""; d=re.sub(r"\D","",t); return f"{int(d[:-2]):,}".replace(",",".")+","+d[-2:]+fim
    t=re.sub(r"(?<=\d)°|(?<=\b[nN])\.?°(?=\s|\d|$)","º",t); return t
def montar(linhas,rapidas,ias):
    combo=[w for l in linhas for w in l if K(w[TXT])]; gr={k:R.Grade(v) for k,v in rapidas.items() if v}; bl={a:blocos(t) for a,(t,_) in ias.items()}; F={a:fichas(b) for a,b in bl.items()}; proj={}
    for a,b in bl.items():
        lin=[c for _,cs in b for c in cs]; proj[a]=ia.projetar([list(c) for c in lin],linhas) if combo and lin else []
    def confere(a):
        ok=n=0
        for w in proj[a]:
            k=K(w[TXT]); n+=bool(k); ok+=w[X] is not None and any(k==K("".join(o[TXT] for o in por_lugar(g,w))) for g in gr.values())
        return n,ok
    nt={a:confere(a) for a in ias}; casa={(a,b):casar(F[a],F[b]) for a in ias for b in ias if a!=b and F[a] and F[b]}
    def central(a):
        """quanto a leitura concorda com as outras duas"""
        return sum(sum("".join(x[1] for x in F[b][j0:j1])==F[a][i][1] for i,(j0,j1) in casa[(a,b)][0].items()) for b in ias if (a,b) in casa)
    pont={a:nt[a][1]-.5*(nt[a][0]-nt[a][1])+.5*central(a)-(.15*nt[a][0] if ias[a][1] else 0) for a in ias if F[a]}
    if not pont: return None,nt,None
    base=max(pont,key=pont.get)
    outras=[a for a in ias if a!=base and (base,a) in casa]
    # posição de cada palavra da base (palavra partida no fim da linha vem em duas)
    lugar={}; por_j=collections.defaultdict(list); j=-1
    for w in proj[base]: por_j[w[1]].append(w)
    for i,(t,k,_,_) in enumerate(F[base]):
        if not R.chave(t): continue
        j+=1
        if k: lugar[i]=por_j.get(j) or [[0,j,0,None,None,None,None,40,t]]
    usadas=set(); gc=R.Grade(combo)
    def decide(i):
        t,k=F[base][i][:2]; votos=collections.defaultdict(lambda:collections.defaultdict(list)); votos[k][base].append(t); contra=0
        for a in outras:
            jj=casa[(base,a)][0].get(i)
            if not jj: contra+=1; continue
            # duas palavras da base para uma da outra leitura ("TRAB ALHO"): não é voto contra
            q="".join(x[1] for x in F[a][jj[0]:jj[1]]); irmas=[x for x in (i-1,i+1) if casa[(base,a)][0].get(x)==jj]
            if irmas:
                if q=="".join(F[base][x][1] for x in sorted([i,*irmas])): votos[k][a].append(t)
                continue
            votos[q][a].append(" ".join(x[0] for x in F[a][jj[0]:jj[1]]))
        ps=lugar[i]; viz={F[base][x][1] for x in (i-1,i+1) if 0<=x<len(F[base])}
        if len(ps)==1 and ps[0][X] is not None:
            for nome,g in gr.items():
                o=por_lugar(g,ps[0])
                if not o: continue
                q="".join(K(x[TXT]) for x in o)
                if q and (q in votos or max(ia.parecida(q,v) for v in votos)>=.34) and not(q in viz and q!=k): votos[q][FAM[nome]].append(" ".join(x[TXT] for x in o))
        elif len(ps)==2:
            for nome,g in gr.items():
                q="".join(K(x[TXT]) for p in ps if p[X] is not None for x in por_lugar(g,p))
                if q and ia.parecida(q,k)>=.34: votos[q][FAM[nome]].append(t if q==k else q)
        for p in ps:
            if p[X] is not None:
                for o in por_lugar(gc,p): usadas.add(id(o))
        def pontos(q):
            s=sum(PESO[f]*(1.25 if len(v)>1 and f in "TP" else 1) for f,v in votos[q].items()); n=R.nota(next(iter(votos[q].values()))[0]); return s+(BONUS*n if n is not None else 0)
        rk=sorted(((pontos(q),len(votos[q]),q) for q in votos if q),reverse=True); melhor=rk[0][2]; fam=votos[melhor]
        graf=collections.Counter()
        for f,v in fam.items():
            for x in v: graf[x]+=GRAF[f]/len(v)
        if melhor==k: graf[t]+=.35
        txt=max(graf,key=graf.get); n=R.nota(txt); tot=sum(p for p,_,_ in rk); parte=rk[0][0]/tot; nf=len(fam); rival=next(((p,c,q) for p,c,q in rk[1:] if c>1 or R.nota(next(iter(votos[q].values()))[0])==1),None)
        if n is None:   # número: só passa sem marca com um leitor rápido e um de IA de acordo, mais um terceiro, e ninguém sério contra
            ias_=sum(f in("L2","L3","GLM") for f in fam); contra_ia=sum(1 for q in votos if q!=melhor for f in votos[q] if f in("L2","L3","GLM"))
            duvida=not(nf>=3 and ias_<nf and contra_ia==0 or ias_==3 or nf>=4)
        elif n==1:   # só a IA diz isto, e as leituras rápidas dizem outra palavra que também existe ("Secretária" x "Secretário")
            contra_r=any(sum(PESO[f] for f in votos[q] if f in "TP" or f in("L2","L3","GLM"))>=.9 and R.nota(next(iter(votos[q].values()))[0])==1 for q in votos if q!=melhor)
            duvida=nf<2 or parte<.34 or contra_r and not any(f in "TP" for f in fam)
        else: duvida=nf<3 and not(nf==2 and parte>.7) or parte<.45 or quase(txt)
        some=nf==1 and contra==len(outras)==2 and melhor==k and not(len(ps)==1 and ps[0][X] is not None and ps[0][CONF]>=90)   # ninguém mais viu: foi a IA que inventou
        return txt,duvida,[q for _,_,q in rk],some
    res={i:decide(i) for i in lugar}
    # trecho em que as outras duas leituras concordam entre si contra a base ("RIO BRANCO" x "RORAIMA"), ou que a base pulou
    troca={}; inclui=collections.defaultdict(list)
    if len(outras)==2:
        a,b=outras; idx=[i for i,x in enumerate(F[base]) if x[1]]; La={(i0,i1):js for i0,i1,js in casa[(base,a)][1]}; Lb={(i0,i1):js for i0,i1,js in casa[(base,b)][1]}
        for ch in set(La)&set(Lb):
            qa,qb=[F[a][j][1] for j in La[ch]],[F[b][j][1] for j in Lb[ch]]; i0,i1=ch
            if not qa or "".join(qa)!="".join(qb): continue
            novo=[F[a][j][0] for j in La[ch]]; certa=all(R.nota(w) in (1,None) for w in novo); alvo=[idx[x] for x in range(i0,i1)]
            if i1-i0<=3 and len(novo)<=12:
                for x in alvo: troca[x]=[]
                onde=alvo[0] if alvo else idx[i0] if i0<len(idx) else None
                if alvo: troca[onde]=[(w,not certa,[]) for w in novo]
                elif onde is not None: inclui[onde]=[(w,not certa,[]) for w in novo]
                else: inclui[len(F[base])]=[(w,not certa,[]) for w in novo]
    novos=collections.defaultdict(list); idx=[i for i,x in enumerate(F[base]) if x[1]]; livres=collections.Counter(K(w[TXT]) for w in combo if id(w) not in usadas); postas=set()
    for a in outras:
        for i0,i1,js in casa[(base,a)][1]:
            if i1-i0>2 or len(js)<2: continue
            por=collections.defaultdict(list)
            for j in js: por[F[a][j][2]].append(j)
            for b_,jj in por.items():
                todas=[j for j,x in enumerate(F[a]) if x[2]==b_ and x[1]]; kk=[F[a][j][1] for j in jj]; conf=sum(livres[q]>0 for q in kk)
                if len(jj)<len(todas) or conf<.5*len(kk): continue
                onde=F[base][idx[i0]][2] if i0<len(idx) else len(bl[base]); ch=(onde,"".join(sorted(kk)))
                if ch in postas: continue
                postas.add(ch); tipo,cs=bl[a][b_]; novos[onde].append([tipo,[[(w,bool(K(w)) and not livres[K(w)],[]) for w in c] for c in cs]])
                for q in kk: livres[q]-=1
    def onde_fica(n):
        ps=[w for w in lugar.get(n,()) if w[X] is not None]; return tuple(ps[0][X:AL+1]) if ps else None
    fora=[]; n=0
    for nb,(tipo,cels) in enumerate(bl[base]):
        fora+=novos.get(nb,[])
        saida=[]
        for c in cels:
            cel=[]
            for palavra in c:
                cel+=inclui.get(n,[])
                if n in troca: cel+=troca[n]
                elif n not in res: cel.append((palavra,False,[]))
                elif not res[n][3]: cel.append((conserta(res[n][0]),*res[n][1:3],onde_fica(n)))
                n+=1
            saida.append(cel)
        fora.append([tipo,saida])
    fora+=novos.get(len(bl[base]),[])
    if inclui.get(n) and fora: fora[-1][1][-1]+=inclui[n]
    frases_feitas(fora)
    # acentos e "R$" depois da escolha
    for b in fora:
        for cel in b[1]:
            for x,w in enumerate(cel):
                t=grafia(w[0]); prox=cel[x+1][0] if x+1<len(cel) else ""
                if t in("RS","R5","R8","Rs","R3") and re.match(r"[\d(]",prox): t="R$"
                elif re.fullmatch(r"R[S358]",t): w=(w[0],True,*w[2:])
                if t=="nó": t="no"
                if re.fullmatch(r"D[EÉÈ]",t) and re.fullmatch(r"[-–—]",prox) or re.match(r"D[EÉÈ]\s?[-–]\s?SE$",t): t="DÊ"+t[2:]
                if t in("n","N") and re.match(r"\d",prox): t+="º"
                if t in("no","No","NO","n°","N°","n.°","N.°") and re.match(r"\d",prox) and not re.match(r"\d+[º°ª]",prox): t={"no":"nº","No":"Nº","NO":"Nº"}.get(t,t.replace("°","º"))
                cel[x]=(t,*w[1:])
        cs=b[1]
        for c,cel in enumerate(cs[:-1]):
            if len(cel)==1 and cel[0][0] in("RS","R5","R8","Rs") and cs[c+1] and re.match(r"\d",cs[c+1][0][0]): cel[0]=("R$",False,[])
    falta=[w for w in combo if id(w) not in usadas and len(K(w[TXT]))>1 and R.nota(w[TXT]) in(1,None) and sum(any(K(o[TXT])==K(w[TXT]) for o in por_lugar(g,w)) for g in gr.values())>=3]
    return fora,nt,(base,falta)
