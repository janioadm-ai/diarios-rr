# as palavras erradas saem marcadas? compara a versão com a transcrição a olho: acerto, e quantos erros ficaram sem marca
import sys; sys.path.insert(0,'/home/claude/leis'); import am_mede as A, unicodedata
def lista(blocos):
    o=[]
    for _,cs in blocos:
        for c in cs:
            for w in c:
                for f in A.fichas(w[0]): o.append((f,w[1],w[0]))
    return o
def medir(V,mostra=True):
    tot=ok=oks=erro=sem=marc=0; fora=[]
    for (p,k),g in A.gab().items():
        G=A.fichas(g); L=[]
        for z in V[p]: L+=lista(z["b"]) if z["b"] else [(f,True,f) for l in z["lt"] for w in l for f in A.fichas(w[8])]
        b,n=A.casa(G,[x[0] for x in L]); par=dict(b); tot+=len(G); ok+=n
        for i,w in enumerate(G):
            if i not in par: erro+=1; viz=[L[par[x]][1] for x in(i-1,i+1) if x in par]; sem+=not any(viz); fora.append((p,k,w,"—",any(viz))); continue
            l=L[par[i]]
            if l[0]==w: oks+=1; continue
            if A.sa(l[0])==A.sa(w): oks+=1; continue
            erro+=1; sem+=not l[1]; fora.append((p,k,w,l[2],l[1]))
        js=[par[i] for i in par]; marc+=sum(L[j][1] for j in range(min(js),max(js)+1))
    print(f"acerto {ok/tot:.1%}; sem contar acento {oks/tot:.1%}; erros {erro}, sem marca {sem}; palavras marcadas {marc} de {tot} ({marc/tot:.1%})")
    if mostra: print("erros sem marca:",[x[:4] for x in fora if not x[4]]); print("erros marcados:",[x[2:4] for x in fora if x[4]][:60])
    return fora
if __name__=="__main__":
    import pickle; medir(pickle.load(open('/home/claude/leis/versao.pkl','rb')))
