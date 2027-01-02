# mede, palavra por palavra e na ordem, o texto de uma página contra o que transcrevi a olho
import re,sys,glob,os,difflib,unicodedata,sqlite3
sa=lambda s: "".join(c for c in unicodedata.normalize("NFD",s) if unicodedata.category(c)!="Mn")
def une(t): return re.sub(r"(\w)-[ \t]*\n\s*([a-zà-ÿA-ZÀ-Ý])",lambda m: m[1]+m[2] if m[2].islower() or (m[1].isupper() and m[2].isupper()) else m[0],t)
RX=re.compile(r"\d[\d.,/-]*\d|\d|[^\W\d_]+|[§]")
def fichas(t):
    t=une(t).replace("N.º","nº").replace("n.º","nº").replace("n.°","nº").replace("N.°","nº").replace("N°","nº").replace("n°","nº").replace("ª","").replace("°","º"); t=re.sub(r"(?i)\b(n|engº?|\d+)\s?[º]",r"\1",t).replace("º",""); o=[]
    for m in RX.findall(t): o.append(re.sub(r"\D","",m) if m[0].isdigit() else m.lower())
    return [x for x in o if x]
def casa(g,l):
    """alinhamento local (Smith-Waterman): quantas palavras do gabarito aparecem iguais, na ordem, no melhor trecho da página"""
    n,m=len(g),len(l); H=[[0.0]*(m+1)]; V=[[0]*(m+1)]; best=(0,0,0)
    for i in range(1,n+1):
        ant,li,vi=H[-1],[0.0]*(m+1),[0]*(m+1)
        for j in range(1,m+1):
            d=ant[j-1]+(1.0 if g[i-1]==l[j-1] else -.35); c=ant[j]-.25; e=li[j-1]-.12; v=max(0.0,d,c,e); li[j]=v; vi[j]=0 if v==0 else 1 if v==d else 2 if v==c else 3
            if v>best[0]: best=(v,i,j)
        H.append(li); V.append(vi)
    _,i,j=best; pares=[]
    while i and j and V[i][j]:
        if V[i][j]==1: pares.append((i-1,j-1)); i-=1; j-=1
        elif V[i][j]==2: i-=1
        else: j-=1
    pares.reverse(); return pares,sum(g[a]==l[b] for a,b in pares)
def gab(): return {tuple(map(int,re.findall(r"\d+",os.path.basename(f)))):open(f).read() for f in sorted(glob.glob('/home/claude/leis/am_gab/*.txt'))}
def medir(textos,mostra=False):
    T=[0,0,0]; o=[]
    for (p,k),g in gab().items():
        G=fichas(g); L=fichas(textos.get(p,"")); b,n=casa(G,L); ns=casa([sa(x) for x in G],[sa(x) for x in L])[1]; T[0]+=len(G); T[1]+=n; T[2]+=ns; o.append(f"p{p}/{k}:{n/len(G):.1%}/{ns/len(G):.1%}")
        if mostra:
            par=dict(b); err=[]
            for x,w in enumerate(G):
                if x not in par: err.append((w,"—"))
                elif L[par[x]]!=w: err.append((w,L[par[x]]))
            print("  ",p,k,err[:60])
    return f"{T[1]/T[0]:.1%} (sem acento {T[2]/T[0]:.1%}) de {T[0]} | "+" ".join(o)
if __name__=="__main__":
    for nome,db in (("antes da alteração 30","/home/claude/antes/doe-1999.sqlite"),("site hoje","/home/claude/rel/novo-1999.sqlite")):
        c=sqlite3.connect(db); t=dict(c.execute("select m.pagina,c.texto from meta m join conteudo c on c.id=m.id where m.data='1999-09-27'")); print(nome,medir(t,nome=="site hoje"))
