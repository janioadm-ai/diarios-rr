# nos diários digitais de 2008 a 2026: como cada palavra é escrita (com e sem acento), separando MAIÚSCULAS de minúsculas
import sqlite3,re,collections,unicodedata,sys,pickle; from multiprocessing import Pool
RX=re.compile(r"[^\W\d_]{3,}")
def ano(a):
    c=sqlite3.connect(f"/home/claude/bancos/acervo/{a}/doe-{a}.sqlite"); U,L=collections.Counter(),collections.Counter()
    for (t,) in c.execute("select texto from conteudo"):
        for w in RX.findall(t or ""):
            if w.isupper(): U[w]+=1
            else: L[w.lower()]+=1
    return U,L
if __name__=="__main__":
    U,L=collections.Counter(),collections.Counter()
    with Pool(2) as p:
        for u,l in p.imap_unordered(ano,range(2008,2027)): U+=u; L+=l; print(len(U),len(L),flush=True)
    pickle.dump((U,L),open('/home/claude/leis/acentos.pkl','wb')); print("pronto")
