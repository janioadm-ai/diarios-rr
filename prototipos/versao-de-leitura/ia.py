# texto da IA (sem posição) -> palavras com posição, alinhadas com as linhas que os leitores rápidos acharam
import html,re,sys,functools,difflib; sys.path.insert(0,'/home/claude/diarios-rr/scripts'); import releitura as R
X,Y,LA,AL,CONF,TXT=R.X,R.Y,R.LA,R.AL,R.CONF,R.TXT
RX_TAG=re.compile(r"<(/?)(\w+)[^>]*>")
def limpar(t):
    """Tira a marcação (tabela em HTML, títulos, negrito, fórmula) e devolve as linhas de texto."""
    t=re.sub(r"!\[[^\]]*\]\([^)]*\)","",t); t=re.sub(r"(?s)```\w*","",t)
    t=RX_TAG.sub(lambda m: "\n" if m[2].lower() in("tr","p","div","table","thead","tbody","li","ul","ol") else " ",t); t=html.unescape(t)
    t=re.sub(r"\$([^$\n]{0,40})\$",lambda m: re.sub(r"\\(?:circ|text|mathrm|mathbf|textbf)|[{}^_\\]",lambda q:"º" if "circ" in q[0] else "",m[1]),t)
    t=re.sub(r"(?m)^\s*(?:#{1,6}|>)\s*","",t); t=re.sub(r"\*\*|__|`","",t); t=re.sub(r"(?m)^\s*\|?[\s|:-]*-{3,}[\s|:-]*$","",t); t=re.sub(r"\s\|\s|^\||\|$"," ",t,flags=re.M)
    t=re.sub(r"(?i)\[\.{0,3}\s*(?:text|image|texto|rest)[^\]]{0,60}\]","",t)
    return [l.split() for l in t.split("\n") if l.split()]
def sem_repetir(linhas,limite=6):
    """A IA às vezes entra em repetição ("ESPECIFICAÇÃO ESPECIFICAÇÃO..."): corta o que passar do limite."""
    fora,ult,n=[],None,0
    for l in linhas:
        k=" ".join(l); n=n+1 if k==ult else 0; ult=k
        if n<limite: fora.append(l)
    return fora
@functools.lru_cache(200000)
def parecida(a,b):
    if a==b: return 1.0
    if not a or not b: return 0.0
    if abs(len(a)-len(b))>max(2,.5*max(len(a),len(b))): return 0.0
    if not set(a)&set(b): return 0.0
    return difflib.SequenceMatcher(None,a,b,autojunk=False).ratio()
def alinhar(A,B):
    """A, B: chaves. Devolve [(i0,i1,j0,j1)] com os trechos casados (1-1, 2-1, 1-2) na ordem."""
    n,m=len(A),len(B); INF=-1e9; G=-.35; S=[[INF]*(m+1) for _ in range(n+1)]; V=[[None]*(m+1) for _ in range(n+1)]; S[0][0]=0
    for i in range(n+1):
        Si=S[i]
        for j in range(m+1):
            if i==j==0: continue
            b,v=INF,None
            if i and S[i-1][j]+G>b: b,v=S[i-1][j]+G,(1,0)
            if j and Si[j-1]+G>b: b,v=Si[j-1]+G,(0,1)
            if i and j:
                p=parecida(A[i-1],B[j-1]); s=S[i-1][j-1]+(2*p-1 if p>=.45 else -.9)
                if s>b: b,v=s,(1,1)
                if i>1 and len(B[j-1])>3 and len(A[i-2])+len(A[i-1])<=len(B[j-1])+2:
                    p=parecida(A[i-2]+A[i-1],B[j-1]); s=S[i-2][j-1]+(2.2*p-1 if p>=.75 else INF)
                    if s>b: b,v=s,(2,1)
                if j>1 and len(A[i-1])>3 and len(B[j-2])+len(B[j-1])<=len(A[i-1])+2:
                    p=parecida(A[i-1],B[j-2]+B[j-1]); s=S[i-1][j-2]+(2.2*p-1 if p>=.75 else INF)
                    if s>b: b,v=s,(1,2)
            S[i][j],V[i][j]=b,v
    o=[]; i,j=n,m
    while i or j:
        di,dj=V[i][j]
        if di and dj: o.append((i-di,i,j-dj,j))
        i,j=i-di,j-dj
    return o[::-1]
def projetar(linhas_ia,linhas):
    """Palavras da IA com a posição das palavras correspondentes. As que não têm par ficam logo depois da anterior (confiança menor)."""
    A=[(w,n) for n,l in enumerate(linhas) for w in l if R.chave(w[TXT])]; B=[(t,n) for n,l in enumerate(linhas_ia) for t in l if R.chave(t)]
    ka,kb=[R.chave(w[TXT]) for w,_ in A],[R.chave(t) for t,_ in B]; pares=alinhar(ka,kb) if ka and kb else []; lugar={}
    livresA=set(range(len(A))); partida={}
    for i0,i1,j0,j1 in pares:
        x0,y0,x1,y1=min(A[i][0][X] for i in range(i0,i1)),min(A[i][0][Y] for i in range(i0,i1)),max(A[i][0][X]+A[i][0][LA] for i in range(i0,i1)),max(A[i][0][Y]+A[i][0][AL] for i in range(i0,i1))
        livresA-=set(range(i0,i1)); tam=[len(kb[j]) for j in range(j0,j1)]; x=x0
        p=R.sem_acento and max(parecida("".join(ka[i0:i1]),"".join(kb[j0:j1])),0)
        if i1-i0==2 and A[i0][1]!=A[i0+1][1]:  # palavra partida no fim da linha ("Contra-" + "tante"): volta a ser dois pedaços
            t=B[j0][0]; c=max(range(1,len(t)),key=lambda c: parecida(R.chave(t[:c]),ka[i0])+parecida(R.chave(t[c:]),ka[i0+1]))
            partida[j0]=[(t[:c]+"-",A[i0][0]),(t[c:],A[i0+1][0])]; lugar[j0]=None; continue
        for j,t in zip(range(j0,j1),tam):
            la=round((x1-x0)*t/sum(tam)); lugar[j]=(x,y0,la,y1-y0,90 if p>=.45 else 70); x+=la
    # sem par na ordem: procura a mesma palavra em outro lugar do pedaço (a IA leu a tabela em outra ordem)
    for j in range(len(B)):
        if j in lugar or len(kb[j])<3: continue
        c=[(parecida(ka[i],kb[j]),-abs(i/len(A)-j/len(B)),i) for i in livresA]; c=[q for q in c if q[0]>=(.99 if kb[j].isdigit() else .8)]
        if c:
            _,_,i=max(c); w=A[i][0]; lugar[j]=(w[X],w[Y],w[LA],w[AL],80); livresA.discard(i)
    fora=[]; ant=None
    for j,(t,n) in enumerate(B):
        if j in partida: fora+=[[n,j,0,w[X],w[Y],w[LA],w[AL],90,q] for q,w in partida[j]]
        elif j in lugar: x,y,la,al,cf=lugar[j]; fora.append([n,j,0,x,y,la,al,cf,t]); ant=fora[-1]
        else: fora.append([n,j,0,None,None,None,None,40,t])
    return fora

FAMILIA=lambda k: "pp" if k.startswith("pp") else "antiga" if k=="antiga" else "tess"
def corrigir(linhas_ia,linhas,leituras,limiar=3):
    """A IA manda no texto; os leitores rápidos confirmam ou corrigem palavra por palavra. Devolve linhas de [palavra, situação, outras leituras],
    situação: 'ok' (outro leitor leu igual), 'trocada' (ficou a forma dos outros), 'so_ia' (só a IA leu assim), 'sem_par' (ninguém mais leu ali)."""
    grades={k:R.Grade(v) for k,v in leituras.items() if v and k!="ia"}; pr=projetar(linhas_ia,linhas); fora=[[] for _ in linhas_ia]; usadas=[]
    for w in pr:
        t,k=w[TXT],R.chave(w[TXT])
        if w[X] is None: fora[w[0]].append([t,"sem_par",[],None]); continue
        votos={}
        for nome,g in grades.items():
            ps=[o for o in g.perto(w) if R._encosta(w,o,.5,.4)]
            if not ps: continue
            ps.sort(key=lambda o:o[X]); q="".join(R.chave(o[TXT]) for o in ps); votos.setdefault(q,[]).append((nome," ".join(o[TXT] for o in ps)))
        usadas.append(w); apoio=votos.get(k,[]) or next((v for q,v in votos.items() if len(k)>2 and k in q and len(q)<=len(k)+3 and not k.isdigit()),[])
        if apoio: fora[w[0]].append([t,"ok",[],w]); continue
        rk=sorted(((len({FAMILIA(n) for n,_ in v}),len(v),q,v) for q,v in votos.items() if q),reverse=True); troca=None
        for fam,n,q,v in rk[:3]:
            f=max(v,key=lambda x: (FAMILIA(x[0])=="tess",len(x[1])))[1]; num,numk=R.nota(f) is None,R.nota(t) is None
            if num!=numk or parecida(q,k)<.5: continue
            if numk: bom=fam>=2 and n>=limiar+1 and len(q)==len(k)
            else: bom=(R.nota(f)==1 and (R.nota(t) or 0)<1 and n>=2) or (R.nota(f)==1 and R.nota(t)!=1)
            if bom: troca=f; break
        outras=[v[0][1] for _,_,_,v in rk[:3]]
        fora[w[0]].append([troca,"trocada",[t]+outras,w] if troca else [t,"so_ia",outras,w])
    return fora
def texto_de(fora): return "\n".join(" ".join(p[0] for p in l) for l in fora if l)
