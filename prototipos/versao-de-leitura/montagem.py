# junta a IA (três leitores), o Tesseract, o PP-OCR e o texto antigo: escolhe cada palavra por votação e marca as duvidosas
import sys,re,html,collections,statistics; sys.path[:0]=['/home/claude/leis','/home/claude/diarios-rr/scripts']
import releitura as R, ia
X,Y,LA,AL,CONF,TXT=R.X,R.Y,R.LA,R.AL,R.CONF,R.TXT
def blocos(t):
    """Texto da IA -> [(tipo, [linhas de palavras])]: 'h' título, 'p' parágrafo, 't' linha de tabela (células separadas por '\\t')."""
    t=re.sub(r"!\[[^\]]*\]\([^)]*\)","",t); t=re.sub(r"(?s)```\w*","",t); t=re.sub(r"(?s)<figure>.*?</figure>","",t); t=re.sub(r"(?im)^\s*\*?type:.*$|^\s*#+\s*(?:table|figure)\b.*$","",t); t=re.sub(r"(?i)\[[^\]\n]{0,40}(?:redacted|cut off|illegible|text|signature|assinatura|stamp|seal|image|logo|handwrit)[^\]\n]{0,40}\]","",t)
    t=re.sub(r"\$([^$\n]{0,60})\$",lambda m: re.sub(r"\\(?:circ|text|mathrm|mathbf|textbf|underline)|[{}^_\\]",lambda q:"º" if "circ" in q[0] else "",m[1]),t)
    t=re.sub(r"[ .…_]*(?:\.{4,}|…{2,}|(?:\. ){4,}|_{5,})[ .…_]*"," .... ",t)   # pontilhado
    t=re.sub(r"(?<!\w)(?:[A-ZÁ-Ú] ){3,}[A-ZÁ-Ú](?!\w)",lambda m:m[0].replace(" ",""),t)   # "D E C R E T A"
    def celula(m):   # às vezes a célula traz dentro dela linhas de outra tabela, em Markdown
        c=re.sub(r"<[^>]+>"," ",m[1])
        if "|" not in c: return re.sub(r"\s+"," ",c).strip()+"\t"
        o=[]
        for l in c.split("\n"):
            if re.fullmatch(r"[\s|:-]*",l): continue
            o.append(re.sub(r"\s*\|\s*","\t",re.sub(r"^\s*\|\s*|^\s*#+\s*","",l)).rstrip(" ")+("" if l.rstrip().endswith("|") else "\t" if "|" in l else ""))
        return "\n".join(o)
    t=re.sub(r"(?is)<t[hd][^>]*>(.*?)</t[hd]>",celula,t); t=re.sub(r"(?i)</tr>","\n",t); t=re.sub(r"(?i)<br\s*/?>"," ",t); t=html.unescape(re.sub(r"<[^>\n]{1,80}>"," ",t))
    o=[]
    for par in re.split(r"\n\s*\n",t):
        for i,l in enumerate(par.split("\n")):
            l=l.rstrip(); cru=l; l=re.sub(r"\*\*|__|`","",l); l=re.sub(r"(?<!\w)\*(\S[^*]*\S|\S)\*(?!\w)",r"\1",l)
            if re.fullmatch(r"[\s|:_*-]*",l): continue
            if "\t" in l or re.match(r"\s*\|.*\|\s*$",l):
                cel=[c.strip() for c in (l.split("\t") if "\t" in l else l.strip().strip("|").split("|"))]
                if any(cel): o.append(("t",[c.split() for c in cel]))
                continue
            k="h" if re.match(r"\s*#{1,6}\s",l) else "p"; w=re.sub(r"^\s*(?:#{1,6}|>)\s*","",l).split()
            if not w: continue
            if k=="p" and i and o and o[-1][0]=="p" and not quebra: o[-1][1][0].extend(w)
            else: o.append((k,[w]))
            quebra=cru.endswith("  ")
        quebra=True
    # repetição em laço: corta
    f=[]; 
    for b in o:
        k=(b[0]," ".join(w for c in b[1] for w in c)); 
        if sum(1 for q in f[-4:] if (q[0]," ".join(w for c in q[1] for w in c))==k)>=3: continue
        f.append(b)
    return f
FAM={"antiga":"antiga","t230":"T","b300":"T","t200":"T","pp150":"P","pp200":"P","pp300":"P","pp100":"P","pp250":"P","pp":"P","m200":"P","L2":"L2","L3":"L3","GLM":"GLM"}
BONUS=1.1
PESO={"L2":1.0,"L3":.9,"GLM":.85,"T":.55,"P":.55,"antiga":.25}
def por_lugar(grade,w,px=.5,py=.4):
    ps=sorted((o for o in grade.perto(w) if R._encosta(w,o,px,py)),key=lambda o:o[X]); return ps
def montar(linhas,rapidas,ias,conferir=None):
    """linhas: as da combinação rápida, no pedaço. rapidas: {leitura: palavras}. ias: {nome: (texto, cortado)}. Devolve blocos com (palavra, dúvida?, alternativas)."""
    combo=[w for l in linhas for w in l if R.chave(w[TXT])]; proj={}; bl={}
    gr={k:R.Grade(v) for k,v in rapidas.items() if v}
    for nome,(t,cortado) in ias.items():
        b=blocos(t); bl[nome]=b; lin=[c for _,cs in b for c in cs]; pr=ia.projetar([[w for w in c] for c in lin],linhas) if combo and lin else []
        # projetar() separa palavra partida no fim da linha em duas; aqui interessa saber de qual palavra da IA veio
        proj[nome]=pr
    def nota_base(nome):
        pr=proj[nome]; ok=0
        for w in pr:
            if w[X] is None: continue
            k=R.chave(w[TXT]); ok+=any(k==R.chave("".join(o[TXT] for o in por_lugar(g,w))) for g in gr.values())
        n=sum(1 for w in pr if R.chave(w[TXT])); return ok-.5*(n-ok)-(.15*n if ias[nome][1] else 0),n,ok
    notas={k:nota_base(k) for k in ias}; base=max(notas,key=lambda k:notas[k][0]) if notas else None
    if base is None or notas[base][0]<.25*len(combo): return None,notas,base
    gia={k:R.Grade([w for w in proj[k] if w[X] is not None]) for k in ias if k!=base and proj[k] and notas[k][2]>.5*notas[k][1]}
    # percorre a base na ordem dela
    it=iter(proj[base]); fora=[]; cobertas=set(); gcombo=R.Grade(combo)
    def decide(w):
        t,k=w[TXT],R.chave(w[TXT])
        if not k: return t,False,[]
        if w[X] is None:
            # só a IA viu: outra IA concorda em algum lugar do pedaço?
            outras=[n for n in ias if n!=base and any(R.chave(o[TXT])==k for o in proj[n])]; conhecida=R.nota(t)==1
            return t,not(outras and (conhecida or len(outras)>1)),[]
        votos=collections.defaultdict(lambda:collections.defaultdict(list)); votos[k][base].append(t)
        for nome,g in {**gr,**gia}.items():
            ps=por_lugar(g,w)
            if ps: votos["".join(R.chave(o[TXT]) for o in ps)][FAM[nome]].append(" ".join(o[TXT] for o in ps))
        for o in por_lugar(gcombo,w): cobertas.add(id(o))
        def pontos(q):
            s=0
            for f,v in votos[q].items(): s+=PESO[f]*(1.25 if len(v)>1 and f in "TP" else 1.0)
            txt=next(iter(votos[q].values()))[0]; n=R.nota(txt); return s+(BONUS*n if n is not None else 0)
        rk=sorted(((pontos(q),len(votos[q]),q) for q in votos if q and (q==k or ia.parecida(q,k)>=.34)),reverse=True); melhor=rk[0][2]; fam=votos[melhor]
        graf=collections.Counter(); 
        for f,v in fam.items():
            for x in v: graf[x]+= {"L2":1.0,"L3":1.0,"GLM":.6,"T":.5,"P":.25,"antiga":.15}[f]/len(v)
        if melhor==k: graf[t]+=.35
        txt=max(graf,key=graf.get); n=R.nota(txt); tot=sum(pontos(q) for q in votos if q); parte=pontos(melhor)/tot if tot else 0; nf=len(fam); IAs=sum(f in("L2","L3","GLM") for f in fam)
        if n is None: duvida=nf<2 or parte<.5 or (nf==2 and parte<.62)
        elif n==1: duvida=nf<2 and not IAs or (nf<2 and len(votos)>2 and parte<.34)
        else: duvida=nf<3 or parte<.45
        alt=[max((x for v in votos[q].values() for x in v),key=len) for _,_,q in rk[1:3]]
        return R.acentuar(txt),duvida,[a for a in alt if a!=txt]
    for tipo,cels in bl[base]:
        saida=[]
        for c in cels:
            cel=[]
            for palavra in c:
                if not R.chave(palavra): cel.append((palavra,False,[])); continue
                w=next(it); txt,d,a=decide(w)
                if w[TXT]!=palavra and palavra.startswith(w[TXT].rstrip("-")) and w[TXT].endswith("-"):  # palavra partida: duas metades
                    w2=next(it); t2,d2,a2=decide(w2); txt=txt.rstrip("-")+t2; d=d or d2; a=[]
                cel.append((txt,d,a,w))
            saida.append(cel)
        fora.append([tipo,saida])
    # palavras que os leitores rápidos confirmam e a base pulou
    falta=[w for w in combo if id(w) not in cobertas and len(R.chave(w[TXT]))>1 and sum(any(R.chave(o[TXT])==R.chave(w[TXT]) for o in por_lugar(g,w)) for g in {**gr,**gia}.values())>=4 and (R.nota(w[TXT]) in (1,None))]
    return fora,notas,(base,falta)
def texto(fora,marca=("","")):
    L=[]
    for tipo,cels in fora: L.append("\t".join(" ".join((marca[0]+p[0]+marca[1] if p[1] else p[0]) for p in c) for c in cels))
    return "\n".join(L)
