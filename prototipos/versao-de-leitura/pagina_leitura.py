# versão de leitura: dos blocos votados à página leve, com atos no índice, tabelas refeitas e o que não deu para ler mostrado como no papel
import sys,re,json,html,pickle,statistics,base64,io,collections; sys.path[:0]=['/home/claude/leis','/home/claude/diarios-rr/scripts']
import releitura as R, montagem2 as M, versao as V, baixar_ed as B, pymupdf, ia
K=M.K; X,Y,LA,AL,TXT=R.X,R.Y,R.LA,R.AL,R.TXT
limpa=lambda t: re.sub(r"\s+"," ",t).strip()
sa=lambda t: R.sem_acento(t).upper()
frase=lambda ws: " ".join(w[0] for w in ws)
ORG=re.compile(r"^(ATOS DO PODER|GOVERNADORIA|SECRETARIA D|MINISTERIO PUBLICO|PROCURADORIA|DEFENSORIA|OUTRAS PUBLICACOES|ASSEMBLEIA LEG|TRIBUNAL D|CASA CIVIL|CASA MILITAR|POLICIA |PREFEITURA)")
ATO=re.compile(r"^((SOSP|SETRABES|[A-Z]{2,9})\s?/\s?)?(LEI|DECRETO|PORTARIA|RESOLUCAO|EXTRATO|DESPACHO|EDITAL|TERMO|DECLARACAO DE|[\"“]DECLARACAO|AVISO|INSTRUCAO|ORDEM|ERRATA|EXTRAVIO|CONVOCACAO)\b")
TOPO=re.compile(r"(?i)^(?=.*di[áa]rio\s+oficial)(?=.*(p[áa]g|boa\s+vista)).{0,120}$|^P[ÁA]G\.? ?\d+$")
def palavras(b): return [w for c in b[1] for w in c]
def duvida(ws): ws=[w for w in ws if K(w[0])]; return sum(w[1] for w in ws)/len(ws) if ws else 0
def pos(w): return w[3] if len(w)>3 and w[3] else None
# ------------------------------------------------------------ pedaços vizinhos leem a mesma linha: fica uma vez só
def sem_repetir(a,b):
    """Tira do começo de b (ou do fim de a) o que os dois pedaços leram. a, b: listas de blocos."""
    fa=[(i,c,x) for i,bl in enumerate(a) for c,cel in enumerate(bl[1]) for x in range(len(cel))][-45:]; fb=[(i,c,x) for i,bl in enumerate(b) for c,cel in enumerate(bl[1]) for x in range(len(cel))][:45]
    ka=[K(a[i][1][c][x][0]) for i,c,x in fa]; kb=[K(b[i][1][c][x][0]) for i,c,x in fb]; melhor=(0,0,0)
    for n in range(4,min(len(ka),len(kb))+1):
        for f in range(0,4):
            for g in range(0,3):
                u=ka[len(ka)-n-f:len(ka)-f]; v=kb[g:g+n]
                if len(u)<n or len(v)<n: continue
                ig=sum(1 for p,q in zip(u,v) if p and q and (p==q or ia.parecida(p,q)>=.75)); 
                if ig>=max(4,.8*n) and ig>melhor[0]: melhor=(ig,n+g,n+f)
    if not melhor[0]: return a,b
    da=sum(a[i][1][c][x][1] for i,c,x in fa[-melhor[2]:]); db=sum(b[i][1][c][x][1] for i,c,x in fb[:melhor[1]])
    tira=lambda bl,ids: [[t,cs2] for i,(t,cs) in enumerate(bl) if any(cs2:=[[w for x,w in enumerate(c_) if (i,c,x) not in ids] for c,c_ in enumerate(cs)])]
    return (a,tira(b,set(fb[:melhor[1]]))) if da<=db else (tira(a,set(fa[-melhor[2]:])),b)
# ------------------------------------------------------------ tabela: as linhas e as colunas voltam pela posição no papel
def em_tabela(blocos,larg,alt):
    """Separa os blocos do pedaço em texto corrido e tabela. Devolve [('p'|'h', palavras) | ('tab', linhas de células)]."""
    ws=[w for b in blocos for w in palavras(b)]; com=[i for i,w in enumerate(ws) if pos(w) and K(w[0])]
    if len(com)<6: return [(b[0] if b[0]!="t" else "p",palavras(b)) for b in blocos]
    r=[[0,0,0,*pos(ws[i]),90,str(i)] for i in com]; h=statistics.median(w[AL] for w in r)
    for w in r: w[AL]=max(w[AL],1)
    inc=R._inclinacao(r,h); lin=[sorted(l,key=lambda w:w[X]) for l in R._encadear(r,h,inc)]; da={}; cel={}
    for n,l in enumerate(lin):
        cs=[[l[0]]]
        for a,b in zip(l,l[1:]): 
            ia_,ib_=int(a[TXT]),int(b[TXT]); entre=ib_>ia_ and ib_-ia_<6 and any(K(ws[j][0]) and not pos(ws[j]) for j in range(ia_+1,ib_))
            if b[X]-a[X]-a[LA]>1.5*h and not entre and not ws[ia_][0].startswith(("....","…")): cs.append([b])
            else: cs[-1].append(b)
        cel[n]=cs
        for w in l: da[int(w[TXT])]=n
    fora=[]; k=0; seg=[]; seg_b=[]; inteira=len(lin)>=6 and sum(len(c)>1 for c in cel.values())>=.5*len(lin) and (sum(len(palavras(b))>40 for b in blocos)==0 or sum(bool(COD.match(w[0])) for w in ws)>=4)
    def fecha():
        if not seg: return
        ids=[i for q in seg for i in q]
        if not inteira and sum(len(cel[n])>1 for n in {da[i] for i in ids if i in da})<3:   # duas linhas não fazem tabela: é texto com vão largo
            fora.extend((b[0] if b[0]!="t" else "p",palavras(b)) for b in seg_b); seg.clear(); seg_b.clear(); return
        ids=[i for q in seg for i in q]; linhas=sorted({da[i] for i in ids if i in da},key=lambda n: statistics.mean(w[Y]+w[AL]/2-inc*(w[X]+w[LA]/2) for w in lin[n])); usados=set(ids); tab=[]
        depois=collections.defaultdict(list); antes=collections.defaultdict(list); ult=None; espera=[]
        comeco={q[0] for q in seg if q}
        for i in ids:   # sem posição no papel: vai com a vizinha; código, começo de bloco e palavra depois de valor abrem a linha seguinte
            t=ws[i][0]
            if i in da:
                if espera: antes[i]=list(espera); espera.clear()
                ult=i; continue
            valor=bool(re.fullmatch(r"R[$S358]|\$?[\d.,]+[,.]\d{1,3}\W?",t)) and not COD.match(t)
            abre=not valor and (i in comeco or COD.match(t) or ult is None or bool(K(t)) and not t[:1].isdigit() and not re.match(r"R[$S358]|Fonte",t) and re.fullmatch(r"[\d.]+,\d\d\W?",ws[i-1][0] if i else ""))
            if espera and not valor or abre and ult is None or abre: espera.append(i)
            elif valor and espera: espera.append(i)
            else: depois[ult].append(i)
        if espera and ult is not None: depois[ult]+=espera
        for n in linhas:
            li=[[ [ws[j] for j in [*antes.get(int(w[TXT]),[]),int(w[TXT]),*depois.get(int(w[TXT]),[])]] for w in c if int(w[TXT]) in usados] for c in cel[n]]; xs=[(min(w[X] for w in c),max(w[X]+w[LA] for w in c)) for c in cel[n] if any(int(w[TXT]) in usados for w in c)]
            li=[[w for g in c for w in g] for c in li if c]; tab.append([li,xs])
        fora.append(("tab",colunas(tab,h))); seg.clear(); seg_b.clear()
    for b in blocos:
        n=len(palavras(b)); ids=list(range(k,k+n)); k+=n; L=[da[i] for i in ids if i in da]
        if inteira: seg.append(ids); seg_b.append(b); continue
        multi=sum(len(cel[x])>1 for x in L)/len(L) if L else 0
        if L and (b[0]=="t" or multi>=.5) and (len(ids)<60 or b[0]=="t"): seg.append(ids); seg_b.append(b); continue
        if seg and 0<n<=5 and b[0]!="h" and not re.match(r"(?i)^(art|§|resolve|decreta)",frase(palavras(b))) and L and any(abs(x-y)<=1 for x in L for y in {da[i] for i in seg[-1] if i in da}): seg.append(ids); seg_b.append(b); continue
        fecha(); fora.append((b[0],palavras(b)))
    fecha()
    return fora
COD=re.compile(r"^(\d{4}\.\d\d|\d{5}|\d{6,8}[.,]?\d*(/\d+)?|\d+\.\d+/\d+)$")
def colunas(tab,h):
    """tab: [[células], [(x0, x1)]] por linha -> linhas com o mesmo número de colunas."""
    for l in tab:   # "R$" junto do valor; pontilhado some
        cs,xs=l; i=0
        while i<len(cs):
            t=limpa(frase(cs[i]))
            if re.fullmatch(r"[.…\s_]+",t): del cs[i],xs[i]; continue
            if re.fullmatch(r"R[S$358]",t) and i+1<len(cs) and re.match(r"[\d.,]+",frase(cs[i+1]).strip()): cs[i+1]=[("R$",False,[])]+cs[i+1]; xs[i+1]=(xs[i][0],xs[i+1][1]); del cs[i],xs[i]; continue
            i+=1
        for c in cs:   # valor ou fonte no fim da célula do texto: separa
            for k,w in enumerate(c[:-1]):
                if re.fullmatch(r"R[S358]",w[0]) and re.match(r"\d",c[k+1][0]): c[k]=("R$",False,[])
    tab=[l for l in tab if l[0]]; n=max(len(l[0]) for l in tab); n=next((m for m in range(n,1,-1) if sum(len(l[0])==m for l in tab)>=max(2,.12*len(tab))),n); ch=[l for l in tab if len(l[0])==n]
    col=[[statistics.median(l[1][k][0] for l in ch),statistics.median(l[1][k][1] for l in ch)] for k in range(n)]; fora=[]
    for cs,xs in tab:
        nova=[[] for _ in range(n)]
        for c,(a,b) in zip(cs,xs):
            k=max(range(n),key=lambda k: (min(b,col[k][1])-max(a,col[k][0]),-abs((a+b)/2-sum(col[k])/2))); nova[k]+=c
        # "... Permanente 001 R$ 8.000,00" numa célula só: reparte pelas colunas da direita
        if n==3 and not nova[1] and not nova[2] or n==3 and nova[0] and not nova[1]:
            t=nova[0]; v=next((q for q in range(len(t)-1,-1,-1) if t[q][0]=="R$"),None)
            if v is not None and v>=1 and not nova[2] and v+1<len(t): nova[2]=t[v:]; t=t[:v]
            elif v==len(t)-1 and nova[2] and nova[2][0][0]!="R$": nova[2]=t[v:]+nova[2]; t=t[:v]
            if len(t)>2 and re.fullmatch(r"0\d\d",t[-1][0]): nova[1]=[t[-1]]; t=t[:-1]
            elif len(t)>2 and sa(t[-1][0])=="FONTE": nova[1]=[t[-1]]; t=t[:-1]
            nova[0]=t
        if n==3 and len(nova[1])>1 and re.fullmatch(r"0\d\d",nova[1][0][0]) and not nova[2]: nova[1],nova[2]=nova[1][:1],nova[1][1:]
        v=re.compile(r"[\d.]+,\d\d")
        if n==3 and len(nova[0])>2 and v.fullmatch(nova[0][-1][0]):
            if not nova[2]: nova[2]=[nova[0].pop()]
            elif K(frase(nova[2])).endswith(K(nova[0][-1][0])): nova[0].pop()
        if n==3 and nova[2] and v.fullmatch(nova[2][0][0]): nova[2]=[("R$",False,[])]+nova[2]
        if n==3 and nova[0] and re.fullmatch(r"R[$S]",nova[0][-1][0]): nova[0].pop()
        if n==3 and nova[1] and sa(nova[1][0][0])=="FONTE" and len(nova[1])==2 and re.fullmatch(r"R[$S]",nova[1][1][0]): nova[1].pop()
        p1=nova[0][0][0] if nova[0] else ""
        if fora and nova[0] and not COD.match(p1) and not re.match(r"NATUREZA|TOTAL|COMPENSA|SUPLEMENT",sa(frase(nova[0]))) and fora[-1][0] and COD.match(fora[-1][0][0][0]) and not any(fora[-1][1:]) and not any(len(c)>3 for c in nova[1:]): fora[-1]=[fora[-1][0]+nova[0],*nova[1:]]; continue
        if fora and not nova[0] and any(nova[1:]) and fora[-1][0] and not any(fora[-1][1:]): fora[-1]=[fora[-1][0],*nova[1:]]; continue
        fora.append(nova)
    return credito(fora)
def credito(linhas):
    """Quadro de crédito orçamentário: código e descrição, fonte e valor. Relido pela forma das palavras, o que sobrou torto se acerta."""
    cod=sum(bool(l[0]) and bool(COD.match(l[0][0][0])) for l in linhas); nat=sum(bool(l[0]) and sa(frase(l[0])).startswith("NATUREZA") for l in linhas)
    if cod<4 or nat<1 or cod+nat<.5*len(linhas): return linhas
    return linhas_de([w for l in linhas for c in l for w in c])
VAL=re.compile(r"\$?\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{0,2})?\W?$")
def linhas_de(T):
    fora=[]; l=None; i=0; nova=lambda: [[],[],[]]
    while i<len(T):
        t=T[i][0]; seg=T[i+1][0] if i+1<len(T) else ""; codigo=COD.match(t) or re.fullmatch(r"\d{1,3}\.\d\d|\d\d",t) and re.fullmatch(r"[-–—]",seg)   # margem cortada: "32.00 –"
        if codigo and (l is None or l[0] or l[2]): l=nova(); fora.append(l); l[0].append(T[i])
        elif sa(t)=="NATUREZA" and sa(seg) in("DA","DE"): l=nova(); fora.append(l); l[0].append(T[i])
        elif re.match(r"(COMPENSACAO|SUPLEMENTACAO|TOTAL)\b",sa(t)): l=nova(); fora.append(l); l[0].append(T[i])
        elif l is None: l=nova(); fora.append(l); l[0].append(T[i])
        elif sa(t)=="FONTE": l[1]=l[1] or [(t,False,[])]
        elif re.fullmatch(r"0\d\d",t) and not l[1] and l[0]: l[1].append(T[i])
        elif re.fullmatch(r"R[$S358]",t): pass
        elif VAL.match(t) and len(re.sub(r"\D","",t))>=3 and l[0]:
            if not l[2]: l[2]=[("R$",False,[]),T[i]]
            elif K(l[2][1][0])!=K(t) and not(l[2][1][1] and not T[i][1]): l[2].append(T[i])
            elif l[2][1][1] and not T[i][1]: l[2][1]=T[i]
        elif re.fullmatch(r"[-–—$]",t) and l[2]: pass
        else: l[0].append(T[i])
        i+=1
    # valor que caiu na linha "Natureza da Despesa" é o da linha de cima, repetido
    for a,b in zip(fora,fora[1:]):
        if b[0] and sa(frase(b[0])).startswith("NATUREZA") and b[2]:
            if not a[2]: a[2]=b[2]
            elif a[2][1][1] and K(a[2][1][0])==K(b[2][1][0]): a[2][1]=(a[2][1][0],False,[])
            b[2]=[]
    return fora
def valor(l):
    """Valor da linha em centavos; None se faltar ou não for um número inteiro com centavos."""
    if len(l[2])!=2: return None
    t=l[2][1][0].strip("$.,;"); return int(re.sub(r"\D","",t)) if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})*[.,]\d\d",t) else None
def somar(linhas):
    """O quadro se confere sozinho: a soma das naturezas dá o valor da ação, e a das ações dá o da unidade. Soma certa tira a dúvida; soma errada põe."""
    nivel=lambda l: 0 if not l[0] else 1 if re.match(r"\d{5}$",l[0][0][0]) else 2 if "/" in l[0][0][0] or re.match(r"\d{6,}",l[0][0][0]) else 3 if re.match(r"\d{1,5}\.\d\d$",l[0][0][0]) else 0
    def marca(l,d): l[2][1]=(l[2][1][0],d,*l[2][1][2:])
    certas=erradas=0
    for alto,baixo in ((2,3),(1,2)):
        k=0
        while k<len(linhas):
            if nivel(linhas[k])!=alto: k+=1; continue
            g=[]; j=k+1
            while j<len(linhas) and not 0<nivel(linhas[j])<=alto and not re.match(r"(COMPENSACAO|SUPLEMENTACAO)",sa(frase(linhas[j][0]))): g+=[linhas[j]] if nivel(linhas[j])==baixo else []; j+=1
            v=[valor(x) for x in g]; total=valor(linhas[k])
            if g and total is not None and None not in v:
                ok=sum(v)==total; certas+=ok; erradas+=not ok
                for x in [linhas[k],*g]:
                    if ok: marca(x,False)
                    elif alto==2 or x is linhas[k]: marca(x,True)
            k=j if alto==1 else k+1
    return certas,erradas
# ------------------------------------------------------------ o que não deu para ler entra como imagem
def caixa(ws):
    p=[pos(w) for w in ws if pos(w)]
    return (min(a[0] for a in p),min(a[1] for a in p),max(a[0]+a[2] for a in p),max(a[1]+a[3] for a in p)) if p else None
LIMITE=.42
def soltas(it): return it[1] if it[0]!="tab" else [w for l in it[1] for c in l for w in c]
def recortar(itens,ped):
    """Trechos seguidos com muita dúvida viram um recorte do papel, da largura do pedaço, do fim do que se leu antes ao começo do que vem depois."""
    fora=[]; grupo=[]
    def fecha(depois=None):
        if not grupo: return
        ws=[w for it in grupo for w in soltas(it)]; cx=caixa(ws)
        if cx is None: fora.extend(grupo) if sum(bool(K(w[0])) for w in ws)>6 else None; grupo.clear(); return   # duas ou três palavras que só a IA viu: invenção
        y0,y1=cx[1]/10-4,cx[3]/10+4
        antes=next((c for it in reversed(fora) if it[0]!="img" and (c:=caixa(soltas(it)))),None); segue=caixa(soltas(depois)) if depois else None
        if antes and antes[3]/10<y1: y0=min(y0,antes[3]/10+1) if y0-antes[3]/10<60 else y0
        if segue and segue[1]/10>y0: y1=max(y1,segue[1]/10-1) if segue[1]/10-y1<60 else y1
        fora.append(("img",(ped[0],max(ped[1],y0),ped[2],min(ped[3],y1)))); grupo.clear()
    def mau(it):
        if it[0]=="tab" and len(it[1])>=12 and duvida(soltas(it))<=.3: return False   # tabela grande: fica, com as marcas
        if it[0]=="tab": ruim=[duvida([w for c in l for w in c])>LIMITE for l in it[1]]; return sum(ruim)>.4*len(ruim)
        return duvida(it[1])>LIMITE and sum(bool(K(w[0])) for w in it[1])>=2
    m=[mau(it) for it in itens]; i=0
    while i<len(m):   # uma ou duas linhas meio lidas entre duas que não deram: vai tudo no mesmo recorte
        if m[i]:
            j=next((j for j in range(i+1,min(i+5,len(m))) if m[j]),None)
            if j and all(duvida(soltas(itens[x]))>=.12 or len(soltas(itens[x]))<=3 for x in range(i+1,j)): m[i+1:j]=[True]*(j-i-1)
        i+=1
    for it,x in zip(itens,m):
        if x: grupo.append(it); continue
        fecha(it); fora.append(it)
    fecha(); return fora
def pontilhado(itens):
    """"Governadoria do Estado........01": vira linha de tabela."""
    fora=[]
    for it in itens:
        if it[0] in "ph" and it[0]!="h":
            t=limpa(frase(it[1])); m=re.match(r"^(.{6,90}?)\s*[.…]{4,}\s*(\d{1,3})$",t) or (re.match(r"^(.{10,90}?[a-zú])\s*(\d{2})$",t) if fora and fora[-1][0]=="tab" and fora[-1][2:] else None)
            if m:
                d=any(w[1] for w in it[1]); l=[[(m[1],d,[])],[(m[2],False,[])]]
                if fora and fora[-1][0]=="tab" and fora[-1][2:]: fora[-1][1].append(l)
                else: fora.append(("tab",[l],"sum"))
                continue
            if fora and fora[-1][0]=="tab" and fora[-1][2:] and len(t)<70 and re.match(r"(?i)secretaria|minist|outras|procurad|governad|atos",t): fora[-1][1].append([it[1],[]]); continue
        fora.append(it)
    return fora
def montar():
    d=pymupdf.open(B.pdf("1999-09-27")); E=[]
    for p in sorted(V.REG):
        peds=[z for z in V.pagina(p)]; itens=[]; ant=None
        for z in peds:
            bl=[b for b in (z["b"] or []) if sum(len(K(w[0])) for w in palavras(b))>1]
            if not bl: continue
            if z["k"]==0 and p>1: bl=[b for b in bl if not("OFICIAL" in sa(frase(palavras(b))) and re.search("BOA VISTA|PAG",sa(frase(palavras(b))))) and not TOPO.match(limpa(frase(palavras(b)))) and not re.match(r"(?i)^(boa vista, \d+ de|di[áa]rio( o\w*)?$|p[áa]g)",limpa(frase(palavras(b))))]
            if not bl or len(" ".join(frase(palavras(b)) for b in bl))<130 and TOPO.match(limpa(" ".join(frase(palavras(b)) for b in bl))): continue
            z["bl"]=bl
            if ant and z["r"][1]<ant["r"][3] and min(z["r"][2],ant["r"][2])-max(z["r"][0],ant["r"][0])>60: ant["bl"],z["bl"]=sem_repetir(ant["bl"],z["bl"])
            ant=z; itens.append(z)
        if p==1:   # o logotipo da primeira página já está no cabeçalho da versão
            corte=next((n for n,z in enumerate(itens) if re.search(r"ANO\s+(DA REP|IX)",sa(" ".join(frase(palavras(b)) for b in z["bl"])))),-1); itens=itens[corte+1:]
        E.append(("pg",p))
        for z in itens:
            for it in pontilhado(recortar(em_tabela(z["bl"],*V.REG[p]["m"]),z["r"])):   # tabela que continua no pedaço seguinte
                if it[0]=="tab" and E[-1][0]=="p" and re.match(r"\d{5}$",E[-1][1][0][0]) and len(it[1][0])==3: E[-1]=("tab",linhas_de(E[-1][1]))
                if it[0]=="p" and E[-1][0]=="tab" and len(E[-1][1][0])==3 and not E[-1][2:] and COD.match(it[1][0][0]) and "R$" in [w[0] for w in it[1]]: it=("tab",linhas_de(it[1]))
                if it[0]=="tab" and E[-1][0]=="tab" and not it[2:] and not E[-1][2:] and len(it[1][0])==len(E[-1][1][0]): E[-1]=("tab",E[-1][1]+it[1])
                else: E.append(it)
    for e in E:
        if e[0]=="tab" and len(e[1][0])==3 and not e[2:]: print("somas certas e erradas:",somar(e[1]),file=sys.stderr)
    return E,d
if __name__=="__main__":
    E,d=montar(); pickle.dump(E,open('/home/claude/leis/elementos.pkl','wb'))
    for e in E:
        if e[0]=="pg": print("=========== página",e[1])
        elif e[0]=="tab":
            print("  TAB"); [print("     "," ¦ ".join(" ".join("«"+w[0]+"»" if w[1] else w[0] for w in c) for c in l)[:190]) for l in e[1]]
        elif e[0]=="img": print("  IMG",[round(v) for v in e[1]])
        else: print("  ",e[0],"|"," ".join("«"+w[0]+"»" if w[1] else w[0] for w in e[1])[:190])
